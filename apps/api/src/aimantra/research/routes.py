"""Video detail and research endpoints (F5). Thin: each checks one permission and calls the service."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from aimantra.core import queue
from aimantra.identity.deps import DB, require
from aimantra.identity.permissions import Permission
from aimantra.identity.service import Current
from aimantra.research import service
from aimantra.research.schemas import ClaimIn, VideoDetail

router = APIRouter(prefix="/api")

Viewer = Annotated[Current, Depends(require(Permission.research_view))]
Editor = Annotated[Current, Depends(require(Permission.research_edit))]


def queue_pack(pack_id: uuid.UUID) -> bool:
    """Queue the research job (after the commit). The jobs module is imported late: see core.queue."""
    from aimantra.research import jobs

    queue.job_app()
    return jobs.queue_pack(pack_id)


def _detail_for_pack(db: DB, pack_id: uuid.UUID) -> VideoDetail:
    pack = service.pack_for(db, pack_id)
    return service.video_detail(db, pack.content_item_id)


@router.get("/videos/{item_id}")
def video(item_id: uuid.UUID, db: DB, cur: Viewer) -> VideoDetail:
    return service.video_detail(db, item_id)


@router.post("/videos/{item_id}/research", status_code=202)
def run_research(item_id: uuid.UUID, db: DB, cur: Editor) -> VideoDetail:
    pack = service.start(db, actor=cur.user, item=service.item_for(db, item_id))
    db.commit()
    queue_pack(pack.id)
    return service.video_detail(db, item_id)


@router.post("/research-packs/{pack_id}/cancel")
def cancel(pack_id: uuid.UUID, db: DB, cur: Editor) -> VideoDetail:
    service.cancel(db, actor=cur.user, pack_id=pack_id)
    db.commit()
    return _detail_for_pack(db, pack_id)


@router.post("/research-packs/{pack_id}/claims", status_code=201)
def add_claim(pack_id: uuid.UUID, body: ClaimIn, db: DB, cur: Editor) -> VideoDetail:
    service.add_claim(db, actor=cur.user, pack_id=pack_id, body=body)
    db.commit()
    return _detail_for_pack(db, pack_id)


@router.put("/claims/{claim_id}")
def update_claim(claim_id: uuid.UUID, body: ClaimIn, db: DB, cur: Editor) -> VideoDetail:
    claim = service.update_claim(db, actor=cur.user, claim_id=claim_id, body=body)
    db.commit()
    return _detail_for_pack(db, claim.pack_id)


@router.delete("/claims/{claim_id}")
def remove_claim(claim_id: uuid.UUID, db: DB, cur: Editor) -> VideoDetail:
    claim = service.remove_claim(db, actor=cur.user, claim_id=claim_id)
    db.commit()
    return _detail_for_pack(db, claim.pack_id)
