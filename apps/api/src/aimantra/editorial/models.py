"""`content_items`: one video idea (docs/03 §5). F4 creates them from Generate with status `idea`;
F6 adds the board, assignee changes, versions and approvals."""

from __future__ import annotations

import enum
import uuid

from sqlalchemy import Enum, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from aimantra.core.db import Base, Timestamped


class ItemStatus(enum.StrEnum):
    """Board columns (docs/02 §3). Until F5 and F6, Generate stops at `idea`."""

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
