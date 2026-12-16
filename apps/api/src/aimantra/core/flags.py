"""Feature flags (docs/04 §2): unfinished work can merge switched off and be turned on from Settings.

A flag is declared here, in code, with what it controls; `sync` adds any missing row (off) at migrate
time. The Owner toggles flags; every change is in the activity log."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from aimantra.core.db import Base, Timestamped
from aimantra.core.errors import AppError
from aimantra.identity.deps import DB, require
from aimantra.identity.permissions import Permission
from aimantra.identity.service import Current, record

# key -> what turning it on does. Later features add their flags here.
REGISTRY: dict[str, str] = {
    "picture_generation": (
        "Make picture: draw a scene's illustration with the free local picture model (F7, D34). Needs the "
        "picture service running on the studio Mac (make image-server)."
    ),
}


class FeatureFlag(Timestamped, Base):
    __tablename__ = "feature_flags"

    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")


def sync(db: Session) -> int:
    """Insert a row (off) for every declared flag that has none. Returns how many were added."""
    have = set(db.scalars(select(FeatureFlag.key)))
    missing = [k for k in REGISTRY if k not in have]
    for k in missing:
        db.add(FeatureFlag(key=k, enabled=False))
    return len(missing)


def is_enabled(db: Session, key: str) -> bool:
    if key not in REGISTRY:
        raise KeyError(f"undeclared feature flag {key!r}")
    return bool(db.scalar(select(FeatureFlag.enabled).where(FeatureFlag.key == key)))


# ---------------------------------------------------------------- API

router = APIRouter(prefix="/api")


class FlagOut(BaseModel):
    key: str
    description: str
    enabled: bool
    notes: str


class FlagPatch(BaseModel):
    enabled: bool | None = None
    notes: str | None = Field(default=None, max_length=1000)


@router.get("/feature-flags")
def list_flags(db: DB, cur: Annotated[Current, Depends(require(Permission.settings_view))]) -> list[FlagOut]:
    rows = {f.key: f for f in db.scalars(select(FeatureFlag))}
    return [
        FlagOut(key=k, description=d, enabled=rows[k].enabled, notes=rows[k].notes)
        for k, d in sorted(REGISTRY.items())
        if k in rows
    ]


@router.patch("/feature-flags/{key}")
def patch_flag(
    key: str, body: FlagPatch, db: DB, cur: Annotated[Current, Depends(require(Permission.settings_manage))]
) -> FlagOut:
    flag = db.scalar(select(FeatureFlag).where(FeatureFlag.key == key))
    if flag is None or key not in REGISTRY:
        raise AppError(404, "not_found", f"No feature flag {key!r}.")
    data: dict[str, object] = {}
    if body.enabled is not None and body.enabled != flag.enabled:
        flag.enabled = body.enabled
        data["enabled"] = body.enabled
    if body.notes is not None and body.notes.strip() != flag.notes:
        flag.notes = body.notes.strip()
        data["notes"] = flag.notes
    if data:
        record(
            db, "feature_flag.changed", actor=cur.user, subject_type="feature_flag", subject_id=key, data=data
        )
        db.commit()
    return FlagOut(key=key, description=REGISTRY[key], enabled=flag.enabled, notes=flag.notes)
