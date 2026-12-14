"""Channel profile endpoints (F2). Everyone can read; only the Owner changes it."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from aimantra.channels import service
from aimantra.channels.options import LABELS
from aimantra.channels.schemas import ChannelOut, ChannelUpdate
from aimantra.identity.deps import DB, require
from aimantra.identity.permissions import Permission
from aimantra.identity.service import Current

router = APIRouter(prefix="/api")

Viewer = Annotated[Current, Depends(require(Permission.channel_view))]
Manager = Annotated[Current, Depends(require(Permission.channel_manage))]


@router.get("/channel")
def get_channel(db: DB, cur: Viewer) -> ChannelOut:
    return service.to_out(service.get_channel(db))


@router.put("/channel")
def put_channel(body: ChannelUpdate, db: DB, cur: Manager) -> ChannelOut:
    ch = service.update(db, actor=cur.user, body=body)
    db.commit()
    return service.to_out(ch)


@router.get("/channel/options")
def channel_options(cur: Viewer) -> dict[str, Any]:
    """The choices the form offers, with labels, so the web app never keeps its own copy."""
    return {
        key: [{"value": v, "label": label} for v, label in items.items()] for key, items in LABELS.items()
    }
