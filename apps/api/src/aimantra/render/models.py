"""The `renders` table (docs/03 §5, F9): one rendered video.

Each request makes a new row, filled in only by its own job: the script version and voice-over it was
made from, the inputs hash (props + media checksums + renderer version and settings: the same hash
gives the same video, so a matching render is reused instead of made again), the file and its sha256
(what F10's approval is bound to), how long it took, and the quality checks."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from aimantra.core.db import Base, Timestamped


class RenderStatus(enum.StrEnum):
    queued = "queued"
    rendering = "rendering"
    checking = "checking"
    ready = "ready"  # made and checked; `checks_ok` says whether every check passed
    failed = "failed"  # couldn't be made (or checked); `error` says why


BUSY = (RenderStatus.queued, RenderStatus.rendering, RenderStatus.checking)


class Render(Timestamped, Base):
    __tablename__ = "renders"

    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("content_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    audio_track_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("audio_tracks.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1, 2, … per video
    status: Mapped[RenderStatus] = mapped_column(
        Enum(
            RenderStatus,
            name="render_status",
            values_callable=lambda x: [m.value for m in x],
            native_enum=False,
            length=16,
        ),
        nullable=False,
        default=RenderStatus.queued,
    )
    inputs_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    renderer_version: Mapped[str] = mapped_column(String(40), nullable=False)  # e.g. 0.2.0+3f2a9c1d0b7e
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    props_path: Mapped[str] = mapped_column(String(255), nullable=False)  # storage key of props.json
    path: Mapped[str | None] = mapped_column(String(255))  # storage key of the MP4
    sha256: Mapped[str | None] = mapped_column(String(64))
    bytes: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    render_ms: Mapped[int | None] = mapped_column(Integer)  # time the renderer took (S2: about 14 s a minute)
    # [{"key", "label", "ok": bool, "value", "expected", "reason"}]
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    checks_ok: Mapped[bool | None] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
