"""`topic_prompts` (docs/03 §5, §7.1): a prompt exactly as a teammate typed it. Immutable: the
editable brief lives on the story; this row keeps the original text, options, links and AI brief."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from aimantra.core.db import Base, Timestamped


class TopicPrompt(Timestamped, Base):
    __tablename__ = "topic_prompts"

    channel_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )  # style, target_seconds, tone
    source_urls: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    asset_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)  # F7
    brief: Mapped[dict[str, Any] | None] = mapped_column(
        JSON
    )  # as the AI wrote it; None if blocked or failed
    brief_model: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    safety_status: Mapped[str] = mapped_column(String(16), nullable=False)  # pass / review / block
    safety_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    author_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
