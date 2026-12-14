"""Research (docs/02 F5, docs/03 §8): read the source articles, let Opus search for corroboration, and
keep the claims with their sources.

The status rules are enforced here, not left to the AI: a claim with no source is dropped; "verified"
needs at least two sources from different publishers, otherwise it is "single_source"; "disputed"
stays disputed. The research text is safety-checked; a block stops the video with the reason."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aimantra.channels.service import get_channel
from aimantra.core.costs import BudgetExceeded, CostEntry
from aimantra.core.db import utcnow
from aimantra.core.errors import AppError
from aimantra.core.logging import get_logger
from aimantra.editorial.models import ContentItem, ItemStatus
from aimantra.identity.models import User
from aimantra.identity.service import record
from aimantra.providers import llm
from aimantra.research.extract import Robots, publisher_of, read_article, site_of
from aimantra.research.models import Claim, ClaimSource, ClaimStatus, PackArticle, PackStatus, ResearchPack
from aimantra.research.schemas import (
    AIClaim,
    ArticleOut,
    ClaimIn,
    ClaimOut,
    PackOut,
    PackSummary,
    ResearchOut,
    SourceOut,
    VideoDetail,
)
from aimantra.safety import service as safety
from aimantra.topics.models import TopicPrompt
from aimantra.trends.fetch import SafeFetcher
from aimantra.trends.models import RawItem, Story, StoryItem, TrendSource
from aimantra.trends.scoring import channel_profile

MAX_ARTICLES = 8
MAX_CLAIMS = 20
RUNNING = {PackStatus.queued, PackStatus.reading, PackStatus.researching}
log = get_logger("research")


# ---------------------------------------------------------------- claim rules


def independent(urls: list[str]) -> int:
    """How many different publishers (by registered domain) the sources come from."""
    return len({site_of(u) for u in urls if site_of(u)})


def status_for(urls: list[str], disputed: bool) -> ClaimStatus:
    if disputed:
        return ClaimStatus.disputed
    return ClaimStatus.verified if independent(urls) >= 2 else ClaimStatus.single_source


def _date(value: str) -> date | None:
    try:
        return date.fromisoformat(value.strip()[:10]) if value.strip() else None
    except ValueError:
        return None


def _web(url: str) -> bool:
    return url.startswith(("http://", "https://")) and len(url) <= 2000


def clean_claims(claims: list[AIClaim]) -> tuple[list[tuple[AIClaim, ClaimStatus, str]], int]:
    """Apply the rules to the AI's claims: (claim, status, note) kept, and how many were dropped."""
    kept: list[tuple[AIClaim, ClaimStatus, str]] = []
    dropped = 0
    for c in claims:
        seen: set[str] = set()
        c.sources = [s for s in c.sources if _web(s.url) and not (s.url in seen or seen.add(s.url))]  # type: ignore[func-returns-value]
        if not c.text.strip() or not c.sources:
            dropped += 1
            continue
        status = status_for([s.url for s in c.sources], c.status == "disputed")
        note = c.notes.strip()
        if c.status == "verified" and status != ClaimStatus.verified:
            note = (
                note + " " if note else ""
            ) + "Marked single-source: its sources aren't from different publishers."
        kept.append((c, status, note))
        if len(kept) == MAX_CLAIMS:
            break
    return kept, dropped


# ---------------------------------------------------------------- starting and running


def item_for(db: Session, item_id: uuid.UUID) -> ContentItem:
    item = db.get(ContentItem, item_id)
    if item is None or item.channel_id != get_channel(db).id:
        raise AppError(404, "not_found", "That video doesn't exist.")
    return item


def latest_pack(db: Session, item_id: uuid.UUID) -> ResearchPack | None:
    return db.scalar(
        select(ResearchPack)
        .where(ResearchPack.content_item_id == item_id)
        .order_by(ResearchPack.number.desc())
    )


def start(db: Session, *, actor: User, item: ContentItem) -> ResearchPack:
    """Create the next research pack for a video (queued). The caller commits, then queues the job."""
    current = latest_pack(db, item.id)
    if current is not None and current.status in RUNNING:
        raise AppError(409, "running", "Research for this video is already running.")
    pack = ResearchPack(
        content_item_id=item.id,
        story_id=item.story_id,
        number=(current.number + 1) if current else 1,
        status=PackStatus.queued,
        requested_by=actor.id,
    )
    db.add(pack)
    if item.status in (ItemStatus.idea, ItemStatus.research):
        item.status = ItemStatus.research
    db.flush()
    record(
        db,
        "research.requested",
        actor=actor,
        subject_type="research_pack",
        subject_id=pack.id,
        data={"video": item.working_title, "number": pack.number},
    )
    return pack


def _source_urls(db: Session, story: Story) -> list[tuple[str, str]]:
    """(url, origin): the prompt's links first, then the story's articles from fact sources (tiers 1 and 2;
    tier 3 is a popularity signal only), best tier first."""
    urls: list[tuple[str, str]] = []
    if story.prompt_id:
        p = db.get(TopicPrompt, story.prompt_id)
        if p is not None:
            urls += [(u, "prompt_link") for u in p.source_urls]
    rows = db.execute(
        select(RawItem.canonical_url)
        .join(StoryItem, StoryItem.raw_item_id == RawItem.id)
        .join(TrendSource, TrendSource.id == RawItem.source_id)
        .where(StoryItem.story_id == story.id, TrendSource.tier < 3)
        .order_by(TrendSource.tier, RawItem.fetched_at)
    ).all()
    urls += [(u, "trend_item") for (u,) in rows]
    seen: set[str] = set()
    return [(u, o) for u, o in urls if not (u in seen or seen.add(u))][:MAX_ARTICLES]  # type: ignore[func-returns-value]


def _topic_text(story: Story) -> str:
    brief = story.brief or {}
    lines = [f"Title: {brief.get('title') or story.title}"]
    if brief.get("angle"):
        lines.append(f"Angle: {brief['angle']}")
    if story.angle_note:
        lines.append(f"Angle note from the team: {story.angle_note}")
    for q in brief.get("key_questions", []):
        lines.append(f"Key question: {q}")
    return "\n".join(lines)


def run_pack(
    db: Session, pack_id: uuid.UUID, fetcher: SafeFetcher, now: datetime | None = None
) -> PackStatus:
    """The research job. An unexpected error fails the pack with a clear note instead of leaving it
    "running" for ever (which would also block a rerun)."""
    try:
        return _run(db, pack_id, fetcher, now)
    except Exception:
        log.exception("research_crashed", pack=str(pack_id))
        db.rollback()
        pack = db.get(ResearchPack, pack_id, populate_existing=True)
        if pack is None or pack.status not in RUNNING:
            raise
        return _finish(db, pack, PackStatus.failed, error="unexpected error; see the worker log")


def _run(db: Session, pack_id: uuid.UUID, fetcher: SafeFetcher, now: datetime | None) -> PackStatus:
    """Every step commits, so progress shows and nothing paid for is lost."""
    pack = db.get(ResearchPack, pack_id, populate_existing=True)  # read it fresh: it may have been cancelled
    if pack is None or pack.status != PackStatus.queued:
        return pack.status if pack else PackStatus.failed
    item = db.get(ContentItem, pack.content_item_id)
    story = db.get(Story, pack.story_id)
    assert item is not None and story is not None
    pack.status, pack.started_at = PackStatus.reading, now or utcnow()
    db.commit()

    robots = Robots(fetcher)
    articles = []
    for url, origin in _source_urls(db, story):
        art = read_article(url, fetcher, robots)
        articles.append(art)
        db.add(
            PackArticle(
                pack_id=pack.id,
                url=url,
                final_url=art.final_url,
                origin=origin,
                publisher=art.publisher,
                title=art.title,
                published_at=art.published_at,
                status=art.status,
                note=art.note,
                chars=len(art.text) if art.status == "ok" else 0,
            )
        )
    db.commit()
    db.refresh(pack)
    if pack.status == PackStatus.cancelled:
        return pack.status

    pack.status = PackStatus.researching
    db.commit()
    readable = [a for a in articles if a.status == "ok"]
    blocks = "\n".join(
        f'<article url="{a.final_url or a.url}" publisher="{a.publisher}" '
        f'published="{a.published_at or ""}">\n{a.text}\n</article>'
        for a in readable
    )
    body = blocks or "(none could be read)"
    user_text = f"<topic>\n{_topic_text(story)}\n</topic>\n<articles>\n{body}\n</articles>"
    try:
        result = llm.run(
            db,
            task="research_pack",
            user_text=user_text,
            schema=ResearchOut,
            system_extra=channel_profile(get_channel(db)),
            user_id=pack.requested_by,
            subject_type="research_pack",
            subject_id=pack.id,
            content_item_id=item.id,
        )
    except (llm.LLMError, BudgetExceeded) as e:
        db.rollback()
        return _finish(db, pack, PackStatus.failed, error=str(e)[:500])
    db.refresh(pack)
    pack.cost_inr = result.cost_inr
    pack.web_searches = result.usage.web_searches
    if pack.status == PackStatus.cancelled:  # stopped while the AI worked: keep the cost, drop the answer
        db.commit()
        return pack.status

    kept, dropped = clean_claims(result.parsed.claims)
    for n, (c, status, note) in enumerate(kept, start=1):
        claim = Claim(
            pack_id=pack.id, position=n, text=c.text.strip(), kind=c.kind, status=status, notes=note
        )
        db.add(claim)
        db.flush()
        for s in c.sources:
            db.add(
                ClaimSource(
                    claim_id=claim.id,
                    url=s.url,
                    publisher=(s.publisher or publisher_of(s.url))[:120],
                    published_at=_date(s.published_at),
                    quote=s.quote[:500],
                )
            )
    pack.summary = result.parsed.summary.strip()
    questions = [q.strip() for q in result.parsed.open_questions if q.strip()]
    if dropped:
        questions.append(f"{dropped} claim(s) without a source were left out.")
    pack.open_questions = questions
    pack.model, pack.prompt_version = f"{result.provider}:{result.model}", result.prompt_version
    db.commit()

    text = "\n".join([pack.summary] + [c.text for c, _, _ in kept])
    verdict = safety.check(
        db,
        subject_type="research_pack",
        subject_id=pack.id,
        text=text,
        banned_topics=get_channel(db).banned_topics,
        user_id=pack.requested_by,
    )
    pack.safety_status, pack.safety_reason = verdict.decision, verdict.reason
    return _finish(db, pack, PackStatus.blocked if verdict.decision == "block" else PackStatus.ready)


def _finish(db: Session, pack: ResearchPack, status: PackStatus, error: str | None = None) -> PackStatus:
    pack.status, pack.error, pack.finished_at = status, error, utcnow()
    record(
        db,
        f"research.{status.value}",
        actor=None,
        subject_type="research_pack",
        subject_id=pack.id,
        data={"number": pack.number, "error": error, "safety": pack.safety_status},
    )
    db.commit()
    log.info("research_finished", pack=str(pack.id), status=status.value, cost_inr=str(pack.cost_inr))
    return status


def cancel(db: Session, *, actor: User, pack_id: uuid.UUID) -> ResearchPack:
    pack = pack_for(db, pack_id)
    if pack.status not in RUNNING:
        raise AppError(409, "not_running", "This research isn't running.")
    pack.status, pack.finished_at = PackStatus.cancelled, utcnow()
    record(
        db,
        "research.cancelled",
        actor=actor,
        subject_type="research_pack",
        subject_id=pack.id,
        data={"number": pack.number},
    )
    return pack


def pack_for(db: Session, pack_id: uuid.UUID) -> ResearchPack:
    pack = db.get(ResearchPack, pack_id)
    if pack is None:
        raise AppError(404, "not_found", "That research pack doesn't exist.")
    item_for(db, pack.content_item_id)
    return pack


# ---------------------------------------------------------------- editing claims


def _editable(db: Session, pack: ResearchPack) -> None:
    latest = latest_pack(db, pack.content_item_id)
    if latest is None or latest.id != pack.id:
        raise AppError(409, "old_pack", "Only the latest research can be changed.")
    if pack.status != PackStatus.ready:
        raise AppError(409, "not_ready", "Claims can be changed once research is ready.")


def _set_sources(db: Session, claim: Claim, body: ClaimIn) -> None:
    for old in db.scalars(select(ClaimSource).where(ClaimSource.claim_id == claim.id)):
        db.delete(old)
    for s in body.sources:
        db.add(
            ClaimSource(
                claim_id=claim.id,
                url=s.url,
                publisher=s.publisher or publisher_of(s.url),
                published_at=s.published_at,
                quote=s.quote,
            )
        )
    claim.status = status_for([s.url for s in body.sources], body.disputed)


def add_claim(db: Session, *, actor: User, pack_id: uuid.UUID, body: ClaimIn) -> Claim:
    pack = pack_for(db, pack_id)
    _editable(db, pack)
    last = db.scalar(select(func.max(Claim.position)).where(Claim.pack_id == pack.id)) or 0
    claim = Claim(
        pack_id=pack.id,
        position=last + 1,
        text=body.text,
        kind=body.kind,
        notes=body.notes,
        status=ClaimStatus.single_source,
        added_by=actor.id,
    )
    db.add(claim)
    db.flush()
    _set_sources(db, claim, body)
    record(
        db,
        "claim.added",
        actor=actor,
        subject_type="claim",
        subject_id=claim.id,
        data={"text": claim.text, "status": claim.status.value},
    )
    return claim


def _claim(db: Session, claim_id: uuid.UUID) -> tuple[Claim, ResearchPack]:
    claim = db.get(Claim, claim_id)
    if claim is None:
        raise AppError(404, "not_found", "That claim doesn't exist.")
    pack = pack_for(db, claim.pack_id)
    _editable(db, pack)
    return claim, pack


def update_claim(db: Session, *, actor: User, claim_id: uuid.UUID, body: ClaimIn) -> Claim:
    claim, _ = _claim(db, claim_id)
    before = {"text": claim.text, "status": claim.status.value}
    claim.text, claim.kind, claim.notes, claim.edited_by = body.text, body.kind, body.notes, actor.id
    _set_sources(db, claim, body)
    record(
        db,
        "claim.edited",
        actor=actor,
        subject_type="claim",
        subject_id=claim.id,
        data={"before": before, "after": {"text": claim.text, "status": claim.status.value}},
    )
    return claim


def remove_claim(db: Session, *, actor: User, claim_id: uuid.UUID) -> Claim:
    claim, _ = _claim(db, claim_id)
    claim.status, claim.edited_by = ClaimStatus.removed, actor.id
    record(
        db, "claim.removed", actor=actor, subject_type="claim", subject_id=claim.id, data={"text": claim.text}
    )
    return claim


# ---------------------------------------------------------------- reading


def pack_out(db: Session, pack: ResearchPack) -> PackOut:
    claims = list(db.scalars(select(Claim).where(Claim.pack_id == pack.id).order_by(Claim.position)))
    sources: dict[uuid.UUID, list[ClaimSource]] = {}
    if claims:
        for s in db.scalars(
            select(ClaimSource)
            .where(ClaimSource.claim_id.in_([c.id for c in claims]))
            .order_by(ClaimSource.created_at)
        ):
            sources.setdefault(s.claim_id, []).append(s)
    articles = db.scalars(
        select(PackArticle).where(PackArticle.pack_id == pack.id).order_by(PackArticle.created_at)
    )
    who = db.get(User, pack.requested_by)
    counts: dict[str, int] = {s.value: 0 for s in ClaimStatus}
    for c in claims:
        counts[c.status.value] += 1
    return PackOut(
        id=pack.id,
        number=pack.number,
        status=pack.status,
        model=pack.model,
        prompt_version=pack.prompt_version,
        summary=pack.summary,
        open_questions=pack.open_questions,
        error=pack.error,
        safety_status=pack.safety_status,
        safety_reason=pack.safety_reason,
        requested_by=pack.requested_by,
        requested_by_name=(who.name or who.email) if who else "",
        created_at=pack.created_at,
        started_at=pack.started_at,
        finished_at=pack.finished_at,
        cost_inr=pack.cost_inr,
        web_searches=pack.web_searches,
        articles=[ArticleOut.model_validate(a, from_attributes=True) for a in articles],
        claims=[
            ClaimOut(
                id=c.id,
                position=c.position,
                text=c.text,
                kind=c.kind,
                status=c.status,
                notes=c.notes,
                added_by=c.added_by,
                edited_by=c.edited_by,
                sources=[SourceOut.model_validate(s, from_attributes=True) for s in sources.get(c.id, [])],
                independent_sources=independent([s.url for s in sources.get(c.id, [])]),
            )
            for c in claims
        ],
        counts=counts,
    )


def video_detail(db: Session, item_id: uuid.UUID) -> VideoDetail:
    item = item_for(db, item_id)
    story = db.get(Story, item.story_id)
    author = db.get(User, item.created_by)
    assert story is not None and author is not None
    packs = list(
        db.scalars(
            select(ResearchPack).where(ResearchPack.content_item_id == item.id).order_by(ResearchPack.number)
        )
    )
    spent = db.scalar(
        select(func.coalesce(func.sum(CostEntry.cost_inr), 0)).where(CostEntry.content_item_id == item.id)
    )
    return VideoDetail(
        id=item.id,
        working_title=item.working_title,
        status=item.status,
        origin=story.origin.value,
        story_id=story.id,
        brief=story.brief,
        angle_note=story.angle_note,
        created_by_name=author.name or author.email,
        created_at=item.created_at,
        safety_status=story.safety_status,
        packs=[
            PackSummary(
                id=p.id, number=p.number, status=p.status, created_at=p.created_at, cost_inr=p.cost_inr
            )
            for p in packs
        ],
        pack=pack_out(db, packs[-1]) if packs else None,
        cost_inr=Decimal(str(spent)),
    )


def as_dict(pack: ResearchPack) -> dict[str, Any]:
    return {"id": str(pack.id), "status": pack.status.value}
