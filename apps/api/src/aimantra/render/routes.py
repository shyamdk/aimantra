"""Video render endpoints (F9). Thin: each checks one permission and calls the service."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from aimantra.core import queue
from aimantra.core.errors import AppError
from aimantra.core.storage import storage
from aimantra.identity.deps import DB, require
from aimantra.identity.permissions import Permission
from aimantra.identity.service import Current
from aimantra.render import service
from aimantra.render.models import RenderStatus
from aimantra.render.schemas import RenderRequestOut, VideoOut

router = APIRouter(prefix="/api")

Viewer = Annotated[Current, Depends(require(Permission.videos_view))]
Maker = Annotated[Current, Depends(require(Permission.video_render))]


def queue_render(render_id: uuid.UUID) -> bool:
    """Queue the render job (after the commit). The jobs module is imported late: see core.queue."""
    from aimantra.render import jobs

    queue.job_app()
    return jobs.queue_render(render_id)


@router.get("/videos/{item_id}/video")
def video(item_id: uuid.UUID, db: DB, cur: Viewer) -> VideoOut | None:
    return service.view(db, item_id)


@router.post("/videos/{item_id}/render", status_code=202)
def make_render(item_id: uuid.UUID, db: DB, cur: Maker) -> RenderRequestOut:
    r, reused = service.request(db, actor=cur.user, item_id=item_id)
    db.commit()
    if not reused:
        queue_render(r.id)
    return RenderRequestOut(render=service.render_out(db, r), reused=reused)


@router.get("/renders/{render_id}/file")
def render_file(render_id: uuid.UUID, db: DB, cur: Viewer) -> FileResponse:
    r = service.render_for(db, render_id)
    if r.status != RenderStatus.ready or not r.path or not storage().exists(r.path):
        raise AppError(404, "not_found", "The video file isn't there.")
    return FileResponse(
        storage().local_path(r.path),
        media_type="video/mp4",
        headers={"x-content-type-options": "nosniff", "content-security-policy": "default-src 'none'"},
    )
