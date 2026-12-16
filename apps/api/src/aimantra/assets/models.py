"""Tables for the asset library (docs/03 §5, F7): assets, scene_assets and picture_requests.

An asset's file never changes once stored (its sha256 is its identity); its provenance, tags and
description can be edited, and every edit is audited. Assets are never deleted while a version uses
them; "removed" hides them from the library."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, Enum, Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from aimantra.core.db import Base, Timestamped


class Origin(enum.StrEnum):
    own = "own"  # taken or made by someone on the team
    licensed = "licensed"  # stock or bought, with a licence
    public_domain = "public_domain"  # for example NASA imagery, Wikimedia public domain
    generated = "generated"  # made by an image model (the illustrated style; not in use yet)


class AssetSafety(enum.StrEnum):
    pending = "pending"  # not screened yet: can't be used
    passed = "pass"
    review = "review"  # the screen flagged it or couldn't run: an Owner or Reviewer must look
    cleared = "cleared"  # an Owner or Reviewer looked after a "review" and allowed it
    blocked = "block"  # never used


def _enum(cls: type[enum.StrEnum], name: str) -> Enum:
    return Enum(cls, name=name, values_callable=lambda x: [m.value for m in x], native_enum=False, length=16)


class Asset(Timestamped, Base):
    __tablename__ = "assets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="image")  # music and clips later
    path: Mapped[str] = mapped_column(String(255), nullable=False)  # storage key
    thumb_path: Mapped[str | None] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False, default="")  # as uploaded, for people
    origin: Mapped[Origin] = mapped_column(_enum(Origin, "asset_origin"), nullable=False, default=Origin.own)
    licence: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    source_url: Mapped[str | None] = mapped_column(String(2048))
    credit: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")  # from the screen, editable
    safety_status: Mapped[AssetSafety] = mapped_column(
        _enum(AssetSafety, "asset_safety"), nullable=False, default=AssetSafety.pending
    )
    safety_reason: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))


class SceneAsset(Timestamped, Base):
    """The picture used for one scene of a script version, with how to frame it in 9:16."""

    __tablename__ = "scene_assets"
    __table_args__ = (UniqueConstraint("version_id", "scene_index"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("content_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scene_index: Mapped[int] = mapped_column(Integer, nullable=False)
    asset_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("assets.id"), nullable=False, index=True)
    # {"x": 0..1, "y": 0..1} focus point and zoom 1..3: the renderer crops 9:16 around the focus
    crop: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False)
    assigned_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)


class PictureStatus(enum.StrEnum):
    queued = "queued"
    working = "working"
    ready = "ready"
    failed = "failed"


class PictureRequest(Timestamped, Base):
    """One "Make picture" for one scene of an approved script version (F7, D34). The picture it makes
    goes into the library as a generated asset; using it on the scene is a separate, human step."""

    __tablename__ = "picture_requests"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("content_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scene_index: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[PictureStatus] = mapped_column(
        _enum(PictureStatus, "picture_status"), nullable=False, default=PictureStatus.queued
    )
    prompt: Mapped[str] = mapped_column(Text, nullable=False)  # exactly what the model was given
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    seconds: Mapped[float | None] = mapped_column(Float)
    asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("assets.id"))
    error: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
