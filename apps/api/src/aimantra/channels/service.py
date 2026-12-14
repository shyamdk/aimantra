"""Channel profile service. Later features call `get_profile` and never hard-code channel rules."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from aimantra.channels.models import Channel
from aimantra.channels.options import ChannelStatus
from aimantra.channels.schemas import ChannelOut, ChannelProfile, ChannelUpdate
from aimantra.core.errors import AppError
from aimantra.identity.models import User
from aimantra.identity.service import record

SEED_FILE = Path(__file__).resolve().parents[3] / "seeds" / "channel.yaml"
PROFILE_FIELDS = tuple(ChannelProfile.model_fields)


def get_channel(db: Session) -> Channel:
    ch = db.scalar(select(Channel).order_by(Channel.created_at).limit(1))
    if ch is None:
        raise AppError(503, "no_channel", "No channel profile yet: run the migrations (make migrate).")
    return ch


def get_profile(db: Session) -> ChannelProfile:
    """The channel's rules and look, checked against the schema. What every AI step reads."""
    return ChannelProfile.model_validate({f: getattr(get_channel(db), f) for f in PROFILE_FIELDS})


def to_out(ch: Channel) -> ChannelOut:
    return ChannelOut.model_validate(
        {f: getattr(ch, f) for f in PROFILE_FIELDS}
        | {"id": ch.id, "status": ch.status, "version": ch.version, "updated_at": ch.updated_at}
    )


def update(db: Session, *, actor: User, body: ChannelUpdate) -> Channel:
    ch = get_channel(db)
    if body.version != ch.version:
        raise AppError(
            409,
            "stale",
            "Someone saved the channel after you opened it. Reload to see their changes, then edit again.",
        )
    new: dict[str, Any] = body.model_dump(mode="json", include=set(PROFILE_FIELDS) | {"status"})
    old: dict[str, Any] = to_out(ch).model_dump(mode="json", include=set(new))
    changes = {k: {"from": old[k], "to": new[k]} for k in new if old[k] != new[k]}
    if not changes:
        return ch
    for k in changes:
        setattr(ch, k, ChannelStatus(new[k]) if k == "status" else new[k])
    ch.version += 1
    record(
        db,
        "channel.updated",
        actor=actor,
        subject_type="channel",
        subject_id=ch.id,
        data={"changes": changes},
    )
    return ch


def seed_if_empty(db: Session, path: Path = SEED_FILE) -> bool:
    """Create the first channel from the YAML seed, only if there is none (edits are never overwritten)."""
    if db.scalar(select(Channel.id).limit(1)) is not None:
        return False
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    profile = ChannelProfile.model_validate(raw)
    db.add(Channel(status=ChannelStatus.draft, version=1, **profile.model_dump(mode="json")))
    record(db, "channel.seeded", actor=None, subject_type="channel", data={"name": profile.name})
    return True
