"""Trend sources and ingestion (docs/03 §7 steps 1 to 3).

Each source is fetched in its own transaction and its own try/except: a broken, slow or malformed
feed records its error on that source and never stops the others."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

import yaml
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from aimantra.channels.service import get_channel
from aimantra.core.config import get_settings
from aimantra.core.db import utcnow
from aimantra.core.errors import AppError
from aimantra.core.logging import get_logger
from aimantra.identity.models import User
from aimantra.identity.service import record
from aimantra.trends import cluster
from aimantra.trends.fetch import FetchError, SafeFetcher
from aimantra.trends.models import RawItem, SourceKind, Story, StoryItem, StoryOrigin, TrendSource
from aimantra.trends.normalise import canonical_url
from aimantra.trends.parsers import (
    ParsedFeed,
    ParsedItem,
    ParseError,
    parse_feed,
    parse_wikipedia_top,
    parse_youtube_chart,
)
from aimantra.trends.schemas import (
    SourceCreate,
    SourceFields,
    SourceOut,
    SourceUpdate,
    StoryItemOut,
    StoryOut,
)

SEED_FILE = Path(__file__).resolve().parents[3] / "seeds" / "trend_sources.yaml"
RESOLVE_LIMIT = 60  # new links followed through redirects per fetch; the rest are kept as given
HISTORY_DAYS = 14
CHART_KINDS = {SourceKind.wikipedia, SourceKind.youtube_chart}
FEED_ACCEPT = "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.9, */*;q=0.5"
log = get_logger("trends")


# ---------------------------------------------------------------- sources


def _counts(db: Session) -> dict[uuid.UUID, int]:
    rows = db.execute(select(RawItem.source_id, func.count()).group_by(RawItem.source_id)).all()
    return {sid: n for sid, n in rows}


def to_out(s: TrendSource, item_count: int) -> SourceOut:
    if not s.enabled:
        status = "off"
    elif s.last_attempt_at is None:
        status = "never"
    elif s.last_error:
        status = "error"
    else:
        status = "ok"
    return SourceOut.model_validate(
        {
            **{f: getattr(s, f) for f in SourceOut.model_fields if hasattr(s, f)},
            "item_count": item_count,
            "status": status,
        }
    )


def list_sources(db: Session) -> list[SourceOut]:
    counts = _counts(db)
    sources = db.scalars(select(TrendSource).order_by(TrendSource.tier, TrendSource.name))
    return [to_out(s, counts.get(s.id, 0)) for s in sources]


def get_source(db: Session, source_id: uuid.UUID) -> TrendSource:
    s = db.get(TrendSource, source_id)
    if s is None:
        raise AppError(404, "not_found", "No such source.")
    return s


def source_out(db: Session, s: TrendSource) -> SourceOut:
    n = db.scalar(select(func.count()).select_from(RawItem).where(RawItem.source_id == s.id)) or 0
    return to_out(s, n)


def _name_taken(db: Session, name: str, except_id: uuid.UUID | None = None) -> bool:
    q = select(TrendSource.id).where(func.lower(TrendSource.name) == name.lower())
    if except_id:
        q = q.where(TrendSource.id != except_id)
    return db.scalar(q) is not None


def create_source(db: Session, *, actor: User, body: SourceCreate) -> TrendSource:
    if _name_taken(db, body.name):
        raise AppError(409, "exists", f"A source called {body.name!r} already exists.")
    s = TrendSource(**body.model_dump(mode="python"))
    db.add(s)
    db.flush()
    record(
        db,
        "source.created",
        actor=actor,
        subject_type="trend_source",
        subject_id=s.id,
        data={"name": s.name, "kind": s.kind.value, "url": s.url, "tier": s.tier},
    )
    return s


def update_source(db: Session, *, actor: User, source_id: uuid.UUID, body: SourceUpdate) -> TrendSource:
    s = get_source(db, source_id)
    current = SourceFields.model_validate({f: getattr(s, f) for f in SourceFields.model_fields})
    merged = current.model_dump() | body.model_dump(exclude_unset=True, exclude_none=True)
    try:  # the whole source is checked again, e.g. the url against a changed kind
        new = SourceFields.model_validate(merged)
    except ValidationError as e:
        raise RequestValidationError(e.errors()) from None
    if new.name != s.name and _name_taken(db, new.name, except_id=s.id):
        raise AppError(409, "exists", f"A source called {new.name!r} already exists.")
    old = current.model_dump(mode="json")
    changes = {k: {"from": old[k], "to": v} for k, v in new.model_dump(mode="json").items() if old[k] != v}
    if not changes:
        return s
    for k in changes:
        setattr(s, k, getattr(new, k))
    if "url" in changes or "kind" in changes:
        s.last_error = None
    record(
        db,
        "source.updated",
        actor=actor,
        subject_type="trend_source",
        subject_id=s.id,
        data={"name": s.name, "changes": changes},
    )
    return s


def delete_source(db: Session, *, actor: User, source_id: uuid.UUID) -> None:
    s = get_source(db, source_id)
    if db.scalar(select(RawItem.id).where(RawItem.source_id == s.id).limit(1)) is not None:
        raise AppError(
            409,
            "in_use",
            "This source has fetched items that stories link to. Turn it off instead of deleting it.",
        )
    record(
        db, "source.deleted", actor=actor, subject_type="trend_source", subject_id=s.id, data={"name": s.name}
    )
    db.delete(s)


def seed_if_empty(db: Session, path: Path = SEED_FILE) -> int:
    """Create the approved sources from the YAML seed, only if there are none. Returns how many."""
    if db.scalar(select(TrendSource.id).limit(1)) is not None:
        return 0
    entries = yaml.safe_load(path.read_text(encoding="utf-8"))
    sources = [SourceCreate.model_validate(e) for e in entries]
    for body in sources:
        db.add(TrendSource(**body.model_dump(mode="python")))
    record(db, "source.seeded", actor=None, subject_type="trend_source", data={"count": len(sources)})
    return len(sources)


def due_sources(db: Session, now: datetime) -> list[TrendSource]:
    """Enabled sources never tried, or last tried at least poll_minutes ago."""
    return [
        s
        for s in db.scalars(select(TrendSource).where(TrendSource.enabled.is_(True)))
        if s.last_attempt_at is None or s.last_attempt_at + timedelta(minutes=s.poll_minutes) <= now
    ]


# ---------------------------------------------------------------- fetching


@dataclass
class Outcome:
    source: str
    ok: bool
    new_items: int = 0
    new_stories: int = 0
    seen: int = 0
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def _download(source: TrendSource, fetcher: SafeFetcher, now: datetime) -> ParsedFeed:
    if source.kind == SourceKind.rss:
        got = fetcher.get(source.url, accept=FEED_ACCEPT)
        return parse_feed(got.content, site_names=[source.name])
    if source.kind == SourceKind.wikipedia:
        project = urlsplit(source.url).path.split("/pageviews/top/", 1)[1].split("/", 1)[0]
        # yesterday's list is published during the day (UTC); fall back to the day before
        for days_back in (1, 2):
            day: date = (now - timedelta(days=days_back)).date()
            url = source.url.replace("{date}", day.strftime("%Y/%m/%d"))
            try:
                got = fetcher.get(url, accept="application/json")
            except FetchError as e:
                if e.status == 404 and days_back == 1:
                    continue
                raise
            return parse_wikipedia_top(got.content, project=project, day=day)
    if source.kind == SourceKind.youtube_chart:
        key = get_settings().youtube_api_key.get_secret_value()
        if not key:
            raise FetchError("YouTube API key isn't set: add YOUTUBE_API_KEY to the settings file")
        sep = "&" if "?" in source.url else "?"
        got = fetcher.get(f"{source.url}{sep}{urlencode({'key': key})}", accept="application/json")
        return parse_youtube_chart(got.content)
    raise FetchError(f"unknown source kind {source.kind}")


def _with_history(old: dict[str, Any], new: dict[str, Any], today: str) -> dict[str, Any]:
    day = str(new.get("day") or today)
    history = dict(old.get("history") or {})
    if "views" in new:
        history[day] = new["views"]
    keep = sorted(history)[-HISTORY_DAYS:]
    return {**new, "history": {d: history[d] for d in keep}}


class _Clusterer:
    """Stories of this channel seen in the last 72 hours, with their headlines, kept current while
    one fetch adds items."""

    def __init__(self, db: Session, channel_id: uuid.UUID, now: datetime):
        self.db, self.channel_id, self.now = db, channel_id, now
        since = now - timedelta(hours=cluster.WINDOW_HOURS)
        rows = db.execute(
            select(Story, RawItem.title)
            .join(StoryItem, StoryItem.story_id == Story.id)
            .join(RawItem, RawItem.id == StoryItem.raw_item_id)
            .where(
                Story.channel_id == channel_id, Story.origin == StoryOrigin.trend, Story.last_seen_at >= since
            )
        ).all()
        self.stories: dict[uuid.UUID, Story] = {}
        self.titles: dict[object, list[str]] = {}
        for story, title in rows:
            self.stories[story.id] = story
            self.titles.setdefault(story.id, []).append(title)

    def place(self, item: RawItem) -> bool:
        """Attach the item to a matching story or start a new one. Returns True for a new story."""
        key = cluster.best_match(item.title, self.titles)
        if key is not None:
            story = self.stories[key]  # type: ignore[index]
            story.last_seen_at = max(story.last_seen_at, self.now)
            self.titles[key].append(item.title)
            created = False
        else:
            story = Story(
                channel_id=self.channel_id,
                title=item.title,
                origin=StoryOrigin.trend,
                first_seen_at=self.now,
                last_seen_at=self.now,
            )
            self.db.add(story)
            self.db.flush()
            self.stories[story.id] = story
            self.titles[story.id] = [item.title]
            created = True
        self.db.add(StoryItem(story_id=story.id, raw_item_id=item.id))
        return created


def _seen_again(
    db: Session, existing: RawItem, parsed: ParsedItem, source: TrendSource, now: datetime
) -> None:
    """A chart entry still in the chart: refresh its numbers and keep its story current."""
    if source.kind not in CHART_KINDS:
        return
    existing.metrics = _with_history(existing.metrics or {}, parsed.metrics, now.date().isoformat())
    story = db.scalar(
        select(Story)
        .join(StoryItem, StoryItem.story_id == Story.id)
        .where(StoryItem.raw_item_id == existing.id)
    )
    if story is not None:
        story.last_seen_at = max(story.last_seen_at, now)


def _ingest(
    db: Session, source: TrendSource, feed: ParsedFeed, fetcher: SafeFetcher, now: datetime
) -> Outcome:
    out = Outcome(source=source.name, ok=True)
    clusterer = _Clusterer(db, get_channel(db).id, now)
    resolved = 0
    for parsed in feed.items:
        try:
            link = canonical_url(parsed.url)
        except ValueError:
            continue
        existing = db.scalar(
            select(RawItem).where(or_(RawItem.link_url == link, RawItem.canonical_url == link))
        )
        if existing is None and source.kind == SourceKind.rss and resolved < RESOLVE_LIMIT:
            resolved += 1
            final = canonical_url(fetcher.resolve(parsed.url))
            if final != link:
                existing = db.scalar(select(RawItem).where(RawItem.canonical_url == final))
        else:
            final = link
        if existing is not None:
            out.seen += 1
            _seen_again(db, existing, parsed, source, now)
            continue
        item = RawItem(
            source_id=source.id,
            canonical_url=final,
            link_url=link,
            title=parsed.title,
            summary=parsed.summary,
            author=parsed.author,
            language=parsed.language,
            published_at=parsed.published_at,
            fetched_at=now,
            metrics=_with_history({}, parsed.metrics, now.date().isoformat()) if parsed.metrics else {},
        )
        db.add(item)
        db.flush()
        out.new_items += 1
        out.new_stories += clusterer.place(item)
    return out


def fetch_source(
    db: Session, source_id: uuid.UUID, fetcher: SafeFetcher, now: datetime | None = None
) -> Outcome:
    """Fetch one source and store what's new. Never raises for a source problem: the error is
    recorded on the source and returned."""
    now = now or utcnow()
    source = db.get(TrendSource, source_id)
    if source is None:
        return Outcome(source=str(source_id), ok=False, error="source no longer exists")
    name = source.name
    source.last_attempt_at = now
    db.commit()
    try:
        feed = _download(source, fetcher, now)
        out = _ingest(db, source, feed, fetcher, now)
        source.last_ok_at = now
        source.last_error = None
        source.last_new_items = out.new_items
        db.commit()
    except (FetchError, ParseError) as e:
        db.rollback()
        out = Outcome(source=name, ok=False, error=str(e)[:500])
    except Exception as e:  # a bug or bad data in one source must not stop the rest
        db.rollback()
        log.exception("trend_fetch_crashed", source=name)
        out = Outcome(
            source=name, ok=False, error=f"unexpected error ({type(e).__name__}); see the worker log"
        )
    if not out.ok:
        failed = db.get(TrendSource, source_id)
        if failed is not None:
            failed.last_error = out.error
            failed.last_new_items = 0
            db.commit()
    log.info("trend_fetch", **out.as_dict())
    return out


def fetch_sources(db: Session, source_ids: list[uuid.UUID], fetcher: SafeFetcher) -> list[Outcome]:
    """Fetch several sources one after another, each isolated from the others."""
    return [fetch_source(db, sid, fetcher) for sid in source_ids]


# ---------------------------------------------------------------- stories


def items_out(db: Session, story_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[StoryItemOut]]:
    """Each story's items with their sources, best tier first."""
    if not story_ids:
        return {}
    rows = db.execute(
        select(StoryItem.story_id, RawItem, TrendSource.name, TrendSource.tier)
        .join(RawItem, RawItem.id == StoryItem.raw_item_id)
        .join(TrendSource, TrendSource.id == RawItem.source_id)
        .where(StoryItem.story_id.in_(story_ids))
        .order_by(TrendSource.tier, RawItem.fetched_at)
    ).all()
    items: dict[uuid.UUID, list[StoryItemOut]] = {}
    for story_id, raw, source_name, tier in rows:
        items.setdefault(story_id, []).append(
            StoryItemOut(
                id=raw.id,
                title=raw.title,
                url=raw.canonical_url,
                source_id=raw.source_id,
                source_name=source_name,
                source_tier=tier,
                published_at=raw.published_at,
                fetched_at=raw.fetched_at,
                metrics=raw.metrics or {},
            )
        )
    return items


def list_stories(db: Session, *, limit: int = 100, since_hours: int | None = None) -> list[StoryOut]:
    channel = get_channel(db)
    q = (
        select(Story)
        .where(Story.channel_id == channel.id, Story.merged_into_id.is_(None))
        .order_by(Story.last_seen_at.desc())
        .limit(limit)
    )
    if since_hours:
        q = q.where(Story.last_seen_at >= utcnow() - timedelta(hours=since_hours))
    stories = list(db.scalars(q))
    items = items_out(db, [s.id for s in stories])
    return [
        StoryOut(
            id=s.id,
            title=s.title,
            origin=s.origin,
            status=s.status,
            first_seen_at=s.first_seen_at,
            last_seen_at=s.last_seen_at,
            source_count=len({i.source_id for i in items.get(s.id, [])}),
            items=items.get(s.id, []),
        )
        for s in stories
    ]
