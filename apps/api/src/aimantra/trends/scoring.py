"""Trend scoring (docs/03 §7 step 4) and the "same story?" check (§7 step 3).

`fit` and `visual` (with a reason and two flags) come from the AI, about ten stories a call. `momentum`,
`novelty` and `confidence` are computed here from what was fetched. `total` is the sum of weight * component
with the weights in config/scoring/v<N>.yaml; the highest version is active, and a change of version
re-ranks stored components without new AI calls. Missing data scores `missing` (0.3), never 0 or 1."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from aimantra.channels.models import Channel
from aimantra.channels.service import get_channel
from aimantra.core.costs import BudgetExceeded
from aimantra.core.db import utcnow
from aimantra.core.logging import get_logger
from aimantra.editorial.models import ContentItem
from aimantra.providers import llm
from aimantra.trends import cluster
from aimantra.trends.models import (
    RawItem,
    Story,
    StoryItem,
    StoryOrigin,
    StoryScore,
    StoryStatus,
    TrendSource,
)

WEIGHTS_DIR = Path(__file__).resolve().parents[3] / "config" / "scoring"
COMPONENTS = ("fit", "momentum", "novelty", "visual", "confidence")
BATCH = 10
SAME_STORY_CONFIDENCE = 0.7  # below this the AI's "same" is treated as "not sure": keep them apart
NOVELTY_DAYS = 30
TIER_CONFIDENCE = {1: 0.8, 2: 0.6, 3: 0.3}  # tier 3 is a popularity signal only, never a fact source
log = get_logger("scoring")
_VERSION = re.compile(r"^v(\d+)\.yaml$")


@dataclass(frozen=True)
class Weights:
    version: str
    weights: dict[str, float]
    missing: float


def active_weights(folder: Path | None = None) -> Weights:
    folder = folder or WEIGHTS_DIR
    files = sorted((int(m.group(1)), p) for p in folder.glob("v*.yaml") if (m := _VERSION.match(p.name)))
    if not files:
        raise RuntimeError(f"no scoring weights in {folder}")
    n, path = files[-1]
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    weights = {k: float(data["weights"][k]) for k in COMPONENTS}
    return Weights(f"v{n}", weights, float(data.get("missing", 0.3)))


def total(components: dict[str, Any], w: Weights) -> float:
    s = 0.0
    for k in COMPONENTS:
        v = components.get(k)
        s += w.weights[k] * (w.missing if v is None else float(v))
    return round(s, 4)


# ---------------------------------------------------------------- local components


@dataclass
class _Item:
    title: str
    summary: str
    source_id: uuid.UUID
    tier: int
    fetched_at: datetime
    metrics: dict[str, Any]


def _items(db: Session, story_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[_Item]]:
    rows = db.execute(
        select(StoryItem.story_id, RawItem, TrendSource.tier)
        .join(RawItem, RawItem.id == StoryItem.raw_item_id)
        .join(TrendSource, TrendSource.id == RawItem.source_id)
        .where(StoryItem.story_id.in_(story_ids))
        .order_by(TrendSource.tier, RawItem.fetched_at)
    ).all()
    out: dict[uuid.UUID, list[_Item]] = {}
    for sid, raw, tier in rows:
        out.setdefault(sid, []).append(
            _Item(raw.title, raw.summary or "", raw.source_id, tier, raw.fetched_at, raw.metrics or {})
        )
    return out


def momentum(items: list[_Item], now: datetime) -> float | None:
    """Distinct sources in 24 and 48 hours, plus a jump in Wikipedia daily views."""
    if not items:
        return None
    n24 = len({i.source_id for i in items if i.fetched_at >= now - timedelta(hours=24)})
    n48 = len({i.source_id for i in items if i.fetched_at >= now - timedelta(hours=48)})
    m = 0.2 * n24 + 0.1 * (n48 - n24)
    for i in items:
        history = i.metrics.get("history") or {}
        days = sorted(history)
        # Wikipedia entries carry daily views (with a "day"); YouTube's view counts are cumulative
        if "day" in i.metrics and len(days) >= 2:
            prev, last = history[days[-2]], history[days[-1]]
            if prev and last and isinstance(prev, int | float) and isinstance(last, int | float):
                m += min(0.4, max(0.0, (last / prev - 1) * 0.2))
    return round(min(1.0, max(0.1, m)), 4)


def novelty(title: str, covered: list[str]) -> float:
    """1 when the channel hasn't made anything like it in 30 days; lower the closer a past title is."""
    closest = max((cluster.similarity(title, c) for c in covered), default=0.0)
    return round(min(1.0, max(0.1, 1 - closest)), 4)


def confidence(items: list[_Item]) -> float | None:
    if not items:
        return None
    best = min(i.tier for i in items)
    independent = len({i.source_id for i in items if i.tier < 3})
    return round(min(1.0, TIER_CONFIDENCE.get(best, 0.3) + 0.1 * max(0, independent - 1)), 4)


def _covered_titles(db: Session, channel_id: uuid.UUID, now: datetime) -> list[str]:
    q = select(ContentItem.working_title).where(
        ContentItem.channel_id == channel_id, ContentItem.created_at >= now - timedelta(days=NOVELTY_DAYS)
    )
    return list(db.scalars(q))


# ---------------------------------------------------------------- AI parts


class StoryScoreOut(BaseModel):
    ref: int
    fit: float = Field(ge=0, le=1)
    visual: float = Field(ge=0, le=1)
    banned_topic: str
    outrage: bool
    reason: str


class StoryBatchScores(BaseModel):
    scores: list[StoryScoreOut]


class SameStoryAnswer(BaseModel):
    ref: int
    same: bool
    confidence: float = Field(ge=0, le=1)


class SameStoryAnswers(BaseModel):
    answers: list[SameStoryAnswer]


def channel_profile(channel: Channel) -> str:
    """The channel's profile as the AI sees it. Stable text, so the system prompt stays cached."""
    pillars = "\n".join(f"- {p}" for p in channel.pillars) or "- (none set)"
    banned = "\n".join(f"- {b}" for b in channel.banned_topics) or "- (none)"
    return (
        f"Channel profile\nNiche: {channel.niche}\nAudience: {channel.audience}\nTone: {channel.tone}\n"
        f"Pillars:\n{pillars}\nBanned topics:\n{banned}"
    )


def _story_payload(ref: int, story: Story, items: list[_Item]) -> dict[str, Any]:
    others = [i.title for i in items if i.title != story.title][:3]
    summary = next((i.summary for i in items if i.summary), "")[:300]
    return {"ref": ref, "headline": story.title, "other_headlines": others, "summary": summary}


def _unscored(db: Session, channel_id: uuid.UUID, now: datetime, limit: int) -> list[Story]:
    q = (
        select(Story)
        .outerjoin(StoryScore, StoryScore.story_id == Story.id)
        .where(
            Story.channel_id == channel_id,
            Story.origin == StoryOrigin.trend,
            Story.merged_into_id.is_(None),
            Story.status.in_([StoryStatus.new, StoryStatus.shortlisted]),
            Story.last_seen_at >= now - timedelta(hours=cluster.WINDOW_HOURS),
            StoryScore.id.is_(None),
        )
        .order_by(Story.last_seen_at.desc())
        .limit(limit)
    )
    return list(db.scalars(q))


def score_new(db: Session, now: datetime | None = None, limit: int = 50) -> int:
    """Score stories that have no score yet, ten to a call. Returns how many were scored. A batch the
    AI fails on is left unscored for the next run; BudgetExceeded stops the run."""
    now = now or utcnow()
    channel = get_channel(db)
    stories = _unscored(db, channel.id, now, limit)
    if not stories:
        return 0
    w = active_weights()
    items = _items(db, [s.id for s in stories])
    covered = _covered_titles(db, channel.id, now)
    done = 0
    for start in range(0, len(stories), BATCH):
        batch = stories[start : start + BATCH]
        payload = [_story_payload(n, s, items.get(s.id, [])) for n, s in enumerate(batch)]
        try:
            result = llm.run(
                db,
                task="score_stories",
                user_text=f"<stories>\n{json.dumps(payload, ensure_ascii=False)}\n</stories>",
                schema=StoryBatchScores,
                system_extra=channel_profile(channel),
                subject_type="story_batch",
                subject_id=batch[0].id,
            )
        except llm.LLMError as e:
            db.commit()  # keep the cost entry of the failed call
            log.warning("score_batch_failed", error=str(e)[:300], stories=len(batch))
            continue
        by_ref = {s.ref: s for s in result.parsed.scores}
        for n, story in enumerate(batch):
            ai = by_ref.get(n)
            its = items.get(story.id, [])
            comps: dict[str, Any] = {
                "fit": None,
                "visual": None,
                "momentum": momentum(its, now),
                "novelty": novelty(story.title, covered),
                "confidence": confidence(its),
            }
            flags: dict[str, Any] = {"banned_topic": "", "outrage": False}
            reason = "The AI didn't return a score for this story; scored conservatively."
            if ai is not None:
                fit = min(ai.fit, 0.2) if ai.outrage else ai.fit  # outrage never ranks a story higher
                comps.update(fit=round(fit, 4), visual=round(ai.visual, 4))
                flags = {"banned_topic": ai.banned_topic.strip(), "outrage": ai.outrage}
                reason = ai.reason.strip()[:500]
            db.add(
                StoryScore(
                    story_id=story.id,
                    weights_version=w.version,
                    components=comps,
                    total=total(comps, w),
                    reason=reason,
                    model=f"{result.provider}:{result.model}",
                    prompt_version=result.prompt_version,
                    flags=flags,
                    cost_inr=(result.cost_inr / len(batch)).quantize(Decimal("0.0001")),
                )
            )
            done += 1
        db.commit()
    return done


def refresh(db: Session, now: datetime | None = None) -> int:
    """Recompute the local components and the total of recent scored stories with the active weights
    (no AI calls). Returns how many changed."""
    now = now or utcnow()
    channel = get_channel(db)
    w = active_weights()
    rows = db.execute(
        select(Story, StoryScore)
        .join(StoryScore, StoryScore.story_id == Story.id)
        .where(
            Story.channel_id == channel.id,
            Story.last_seen_at >= now - timedelta(hours=cluster.WINDOW_HOURS),
            Story.status != StoryStatus.rejected,
        )
    ).all()
    if not rows:
        return 0
    items = _items(db, [s.id for s, _ in rows])
    covered = _covered_titles(db, channel.id, now)
    changed = 0
    for story, sc in rows:
        its = items.get(story.id, [])
        comps = {
            **sc.components,
            "momentum": momentum(its, now),
            "novelty": novelty(story.title, covered),
            "confidence": confidence(its),
        }
        t = total(comps, w)
        if comps != sc.components or t != sc.total or sc.weights_version != w.version:
            sc.components, sc.total, sc.weights_version = comps, t, w.version
            changed += 1
    db.commit()
    return changed


def apply_weights(db: Session) -> int:
    """Re-rank every stored score made under an older weights version. Cheap; no AI calls."""
    w = active_weights()
    stale = list(db.scalars(select(StoryScore).where(StoryScore.weights_version != w.version)))
    for sc in stale:
        sc.total, sc.weights_version = total(sc.components, w), w.version
    return len(stale)


# ---------------------------------------------------------------- same story?


def borderline_pairs(db: Session, now: datetime, limit: int = 20) -> list[tuple[Story, Story, str, str]]:
    """(older, newer, older headline, newer headline) for unscored new stories whose headline is close
    to a recent story's but wasn't matched by the rules."""
    channel = get_channel(db)
    since = now - timedelta(hours=cluster.WINDOW_HOURS)
    recent = list(
        db.scalars(
            select(Story).where(
                Story.channel_id == channel.id,
                Story.origin == StoryOrigin.trend,
                Story.merged_into_id.is_(None),
                Story.last_seen_at >= since,
            )
        )
    )
    fresh = {s.id for s in _unscored(db, channel.id, now, 200)}
    pairs: list[tuple[Story, Story, str, str]] = []
    seen: set[uuid.UUID] = set()
    for new in sorted((s for s in recent if s.id in fresh), key=lambda s: s.first_seen_at, reverse=True):
        best: tuple[float, Story] | None = None
        for old in recent:
            if old.id == new.id or old.id in seen or old.first_seen_at > new.first_seen_at:
                continue
            if cluster.borderline(new.title, old.title):
                sim = cluster.similarity(new.title, old.title)
                if best is None or sim > best[0]:
                    best = (sim, old)
        if best is not None:
            pairs.append((best[1], new, best[1].title, new.title))
            seen.add(new.id)
        if len(pairs) >= limit:
            break
    return pairs


def merge(db: Session, older: Story, newer: Story) -> None:
    """Move the newer story's items to the older one; the newer one is kept, marked as merged."""
    db.execute(update(StoryItem).where(StoryItem.story_id == newer.id).values(story_id=older.id))
    older.last_seen_at = max(older.last_seen_at, newer.last_seen_at)
    newer.merged_into_id = older.id
    db.flush()


def merge_same_stories(db: Session, now: datetime | None = None) -> int:
    """Ask the AI about borderline pairs, once each, and merge the confident "same" answers."""
    now = now or utcnow()
    pairs = borderline_pairs(db, now)
    if not pairs:
        return 0
    payload = [{"ref": n, "a": a, "b": b} for n, (_, _, a, b) in enumerate(pairs)]
    try:
        result = llm.run(
            db,
            task="same_story",
            user_text=f"<pairs>\n{json.dumps(payload, ensure_ascii=False)}\n</pairs>",
            schema=SameStoryAnswers,
            subject_type="story_pairs",
            subject_id=pairs[0][1].id,
        )
    except llm.LLMError as e:
        db.commit()
        log.warning("same_story_failed", error=str(e)[:300], pairs=len(pairs))
        return 0
    merged = 0
    for ans in result.parsed.answers:
        if 0 <= ans.ref < len(pairs) and ans.same and ans.confidence >= SAME_STORY_CONFIDENCE:
            older, newer, _, _ = pairs[ans.ref]
            if newer.merged_into_id is None and older.merged_into_id is None:
                merge(db, older, newer)
                merged += 1
    db.commit()
    return merged


LOCK_KEY = 4_200_401  # Postgres advisory lock: one scoring run at a time, job or not


def run_all(db: Session, now: datetime | None = None) -> dict[str, int]:
    """The scoring job: merge, score new stories, refresh the rest. Stops AI work at the budget cap.
    If another run holds the lock, this one does nothing (no duplicate paid calls)."""
    now = now or utcnow()
    out = {"merged": 0, "scored": 0, "refreshed": 0, "budget_reached": 0, "skipped": 0}
    # held on its own connection: the session's connection changes after every commit
    with db.get_bind().connect().execution_options(isolation_level="AUTOCOMMIT") as lock:  # type: ignore[union-attr]
        if not lock.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY}):
            out["skipped"] = 1
            return out
        try:
            try:
                out["merged"] = merge_same_stories(db, now)
                out["scored"] = score_new(db, now)
            except BudgetExceeded:
                db.rollback()
                out["budget_reached"] = 1
                log.warning("scoring_budget_reached")
            out["refreshed"] = refresh(db, now)
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
    return out
    try:
        try:
            out["merged"] = merge_same_stories(db, now)
            out["scored"] = score_new(db, now)
        except BudgetExceeded:
            db.rollback()
            out["budget_reached"] = 1
            log.warning("scoring_budget_reached")
        out["refreshed"] = refresh(db, now)
    finally:
        db.rollback()
        db.connection().execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
        db.commit()
    return out
