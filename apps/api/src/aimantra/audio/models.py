"""The `audio_tracks` table (docs/03 §5, F8).

Each request for a voice-over makes a new track (never edited afterwards except by its own job, which
fills it in): the voice, every scene's clip, the word timings for captions, the loudness, the music,
and what it cost. Clips are stored by a hash of voice and spoken text, so a new track only pays for
scenes whose words changed, and "redo this scene" makes a fresh take of that one scene."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, DateTime, Enum, Float, ForeignKey, Integer, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from aimantra.core.db import Base, Timestamped


class TrackStatus(enum.StrEnum):
    queued = "queued"
    working = "working"
    ready = "ready"
    failed = "failed"


class AudioTrack(Timestamped, Base):
    __tablename__ = "audio_tracks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("content_items.id"), nullable=False, index=True
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("content_versions.id"), nullable=False, index=True
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1, 2, … per video
    status: Mapped[TrackStatus] = mapped_column(
        Enum(
            TrackStatus,
            name="track_status",
            values_callable=lambda x: [m.value for m in x],
            native_enum=False,
            length=16,
        ),
        nullable=False,
        default=TrackStatus.queued,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    voice_id: Mapped[str] = mapped_column(String(200), nullable=False)  # e.g. kokoro:af_heart
    redo_scene: Mapped[int | None] = mapped_column(Integer)  # the scene this request re-took, if any
    music_asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("assets.id"), index=True)
    path: Mapped[str | None] = mapped_column(String(255))  # voice only, normalised (storage key)
    mix_path: Mapped[str | None] = mapped_column(String(255))  # voice + music, normalised
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    lufs: Mapped[float | None] = mapped_column(Float)
    true_peak: Mapped[float | None] = mapped_column(Float)
    mix_lufs: Mapped[float | None] = mapped_column(Float)
    mix_true_peak: Mapped[float | None] = mapped_column(Float)
    # [{"w": word as written in the script, "s": ms, "e": ms, "scene": index}]
    word_timings: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    # [{"index", "text", "spoken", "clip", "start_ms", "end_ms", "characters", "new": bool}]
    scenes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    cost_inr: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, default=Decimal(0))
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
