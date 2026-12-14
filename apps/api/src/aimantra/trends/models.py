"""Tables for the trend pipeline (docs/03 §5): trend_sources, raw_items, stories, story_items."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Enum, Float, ForeignKey, Integer, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from aimantra.core.db import Base, Timestamped, utcnow


class SourceKind(enum.StrEnum):
    rss = "rss"  # RSS or Atom feed
    wikipedia = "wikipedia"  # Wikimedia "top pageviews" API
    youtube_chart = "youtube_chart"  # YouTube Data API "most popular" chart


class StoryOrigin(enum.StrEnum):
    trend = "trend"
    prompt = "prompt"  # F4


class StoryStatus(enum.StrEnum):
    new = "new"
    shortlisted = "shortlisted"
    rejected = "rejected"
    picked = "picked"


def _enum(cls: type[enum.StrEnum], name: str) -> Enum:
    return Enum(cls, name=name, values_callable=lambda x: [m.value for m in x], native_enum=False, length=16)


class TrendSource(Timestamped, Base):
    __tablename__ = "trend_sources"

    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    kind: Mapped[SourceKind] = mapped_column(_enum(SourceKind, "source_kind"), nullable=False)
    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    # 1 official or peer-reviewed, 2 established newsroom, 3 popularity signal only (never a fact source)
    tier: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    poll_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    last_new_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class RawItem(Timestamped, Base):
    """One fetched entry. `canonical_url` is the link after redirects and clean-up; `link_url` is the
    feed's own link cleaned up the same way, so an item is recognised without resolving it again."""

    __tablename__ = "raw_items"

    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("trend_sources.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    canonical_url: Mapped[str] = mapped_column(String(2000), nullable=False, unique=True)
    link_url: Mapped[str] = mapped_column(String(2000), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    author: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    language: Mapped[str | None] = mapped_column(String(8))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    # chart sources only: views, rank and a short daily history (for momentum in F4)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class Story(Timestamped, Base):
    __tablename__ = "stories"

    channel_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    origin: Mapped[StoryOrigin] = mapped_column(
        _enum(StoryOrigin, "story_origin"), nullable=False, default=StoryOrigin.trend
    )
    prompt_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("topic_prompts.id"))
    angle_note: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    status: Mapped[StoryStatus] = mapped_column(
        _enum(StoryStatus, "story_status"), nullable=False, default=StoryStatus.new
    )
    # F4: the editable topic brief (title, angle, key_questions, style, target_seconds, tone)
    brief: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    # F4: the latest topic safety check (pass / review / block) and its reason; None = not checked yet
    safety_status: Mapped[str | None] = mapped_column(String(16))
    safety_reason: Mapped[str | None] = mapped_column(Text)
    # F4: set when the newer story was merged into this one by the "same story?" check
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("stories.id", ondelete="SET NULL")
    )


class StoryScore(Timestamped, Base):
    """The current score of a trend story (docs/03 §7 step 4). `components` holds every part (0 to 1),
    plus the AI's flags; `total` is recomputed from them whenever the weights version changes."""

    __tablename__ = "story_scores"

    story_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    weights_version: Mapped[str] = mapped_column(String(16), nullable=False)
    components: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    total: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    model: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    flags: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)  # banned_topic, outrage
    # this story's share of its batch's AI cost, in ₹ (the ledger has the exact per-call entries)
    cost_inr: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, default=Decimal(0))


class StoryItem(Timestamped, Base):
    """Story ↔ raw item. Each item belongs to exactly one story."""

    __tablename__ = "story_items"

    story_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    raw_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("raw_items.id", ondelete="CASCADE"), nullable=False, unique=True
    )
