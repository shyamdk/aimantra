"""Editorial tables (docs/03 §5): `content_items` (one video, on the board), `content_versions`
(immutable script + storyboard), `approvals` (gate decisions bound to an exact hash), `comments` and
`notifications`. Versions and approvals are append-only (database trigger)."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from aimantra.core.db import Base, Timestamped


class ItemStatus(enum.StrEnum):
    """Board columns (docs/02 §3): Generate → research (F5) → script draft → script review (F6) → …"""

    idea = "idea"
    research = "research"
    script = "script"
    script_review = "script_review"
    production = "production"
    video_review = "video_review"
    ready = "ready"
    published = "published"


class ContentItem(Timestamped, Base):
    __tablename__ = "content_items"

    channel_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    story_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stories.id"), nullable=False, unique=True)
    working_title: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[ItemStatus] = mapped_column(
        Enum(
            ItemStatus,
            name="item_status",
            values_callable=lambda x: [m.value for m in x],
            native_enum=False,
            length=16,
        ),
        nullable=False,
        default=ItemStatus.idea,
    )
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    # F6: the AI draft job for this video: "" (none), queued, running, failed
    draft_status: Mapped[str] = mapped_column(String(16), nullable=False, default="", server_default="")
    draft_error: Mapped[str | None] = mapped_column(Text)


class ContentVersion(Timestamped, Base):
    """One immutable script + storyboard. Every edit, draft or regenerated scene is a new version."""

    __tablename__ = "content_versions"
    __table_args__ = (UniqueConstraint("item_id", "number"),)

    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1, 2, … per video
    parent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("content_versions.id"))
    based_on_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("content_versions.id"))
    pack_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("research_packs.id"))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    change: Mapped[str] = mapped_column(String(200), nullable=False, default="")  # "AI draft", "edited", …
    model: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id")
    )  # null when written by AI
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    flags: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    safety_status: Mapped[str | None] = mapped_column(String(16))
    safety_reason: Mapped[str | None] = mapped_column(Text)
    cost_inr: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, default=Decimal(0))


class Decision(enum.StrEnum):
    approved = "approved"
    rejected = "rejected"


class Approval(Timestamped, Base):
    __tablename__ = "approvals"
    __table_args__ = (Index("ix_approvals_subject", "subject_type", "subject_id"),)

    subject_type: Mapped[str] = mapped_column(String(32), nullable=False)  # content_version / render
    subject_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    subject_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[Decision] = mapped_column(
        Enum(
            Decision,
            name="decision",
            values_callable=lambda x: [m.value for m in x],
            native_enum=False,
            length=16,
        ),
        nullable=False,
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    decided_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    self_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Comment(Timestamped, Base):
    __tablename__ = "comments"
    __table_args__ = (Index("ix_comments_subject", "subject_type", "subject_id"),)

    subject_type: Mapped[str] = mapped_column(String(32), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scene_index: Mapped[int | None] = mapped_column(Integer)
    author_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Notification(Timestamped, Base):
    __tablename__ = "notifications"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # assigned / review / approved / rejected / …
    text: Mapped[str] = mapped_column(Text, nullable=False)
    item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("content_items.id", ondelete="CASCADE")
    )
    subject_type: Mapped[str | None] = mapped_column(String(32))
    subject_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
