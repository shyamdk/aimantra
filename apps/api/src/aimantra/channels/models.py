"""The `channels` table (docs/03 §5). Phase 1 has exactly one row."""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, Enum, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from aimantra.channels.options import ChannelStatus
from aimantra.core.db import Base, Timestamped


class Channel(Timestamped, Base):
    __tablename__ = "channels"

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[ChannelStatus] = mapped_column(
        Enum(
            ChannelStatus,
            name="channel_status",
            values_callable=lambda x: [m.value for m in x],
            native_enum=False,
            length=16,
        ),
        nullable=False,
    )
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    niche: Mapped[str] = mapped_column(String(200), nullable=False)
    audience: Mapped[str] = mapped_column(Text, nullable=False)
    tone: Mapped[str] = mapped_column(Text, nullable=False)
    pillars: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    banned_topics: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    style_defaults: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    voice_id: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    pronunciations: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False, default=list)
    target_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    # bumped on every save, so a save based on an older copy is refused instead of overwriting
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
