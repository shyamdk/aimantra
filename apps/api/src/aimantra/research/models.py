"""Tables for research (docs/03 §5, §8): research_packs, pack_articles, claims, claim_sources.

A pack is one research run for a video; running research again makes a new pack, so earlier packs and
their claims stay as they were. Editors change claims in the latest pack; every change is audited."""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from aimantra.core.db import Base, Timestamped


class PackStatus(enum.StrEnum):
    queued = "queued"
    reading = "reading"  # fetching and extracting the source articles
    researching = "researching"  # the AI is searching and writing claims
    ready = "ready"
    blocked = "blocked"  # the safety check on the research text blocked it
    failed = "failed"
    cancelled = "cancelled"


class ClaimStatus(enum.StrEnum):
    verified = "verified"  # at least two independent sources
    single_source = "single_source"
    disputed = "disputed"  # sources disagree; see the note
    removed = "removed"  # taken out by an editor (kept for the record)


def _enum(cls: type[enum.StrEnum], name: str) -> Enum:
    return Enum(cls, name=name, values_callable=lambda x: [m.value for m in x], native_enum=False, length=16)


class ResearchPack(Timestamped, Base):
    __tablename__ = "research_packs"
    __table_args__ = (UniqueConstraint("content_item_id", "number"),)

    content_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    story_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stories.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1, 2, … per video
    status: Mapped[PackStatus] = mapped_column(_enum(PackStatus, "pack_status"), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    open_questions: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    safety_status: Mapped[str | None] = mapped_column(String(16))
    safety_reason: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cost_inr: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, default=Decimal(0))
    web_searches: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class PackArticle(Timestamped, Base):
    """A source article the pack tried to read, and what happened."""

    __tablename__ = "pack_articles"

    pack_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("research_packs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    final_url: Mapped[str] = mapped_column(String(2000), nullable=False, default="")
    origin: Mapped[str] = mapped_column(String(16), nullable=False)  # trend_item / prompt_link
    publisher: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    published_at: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # ok / robots / paywall / too_short / …
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    chars: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Claim(Timestamped, Base):
    __tablename__ = "claims"

    pack_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("research_packs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(
        String(16), nullable=False, default="fact"
    )  # number / date / name / fact
    status: Mapped[ClaimStatus] = mapped_column(_enum(ClaimStatus, "claim_status"), nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    added_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id")
    )  # None: written by the AI
    edited_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))


class ClaimSource(Timestamped, Base):
    __tablename__ = "claim_sources"

    claim_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("claims.id", ondelete="CASCADE"), nullable=False, index=True
    )
    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    publisher: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    published_at: Mapped[date | None] = mapped_column(Date)
    quote: Mapped[str] = mapped_column(Text, nullable=False, default="")
