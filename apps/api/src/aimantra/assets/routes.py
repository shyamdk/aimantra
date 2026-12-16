"""Asset library endpoints (F7). Thin: each checks one permission and calls the service."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError

from aimantra.assets import audio_files, images, service
from aimantra.assets.schemas import AssetMetaIn, AssetOut, SceneAssetIn, SuggestResult, VisualsOut
from aimantra.core import queue
from aimantra.core.errors import AppError
from aimantra.core.storage import storage
from aimantra.identity.deps import DB, require
from aimantra.identity.permissions import Permission
from aimantra.identity.service import Current

router = APIRouter(prefix="/api")

Viewer = Annotated[Current, Depends(require(Permission.assets_view))]
Editor = Annotated[Current, Depends(require(Permission.assets_edit))]
Clearer = Annotated[Current, Depends(require(Permission.assets_clear))]


class ClearIn(BaseModel):
    note: str = Field(..., max_length=500)


def queue_picture(request_id: uuid.UUID) -> bool:
    """Queue Make picture (after the commit)."""
    from aimantra.assets import jobs

    queue.job_app()
    return jobs.queue_picture(request_id)


def queue_screen(asset_id: uuid.UUID) -> bool:
    """Queue the image screen (after the commit). The jobs module is imported late: see core.queue."""
    from aimantra.assets import jobs

    queue.job_app()
    return jobs.queue_screen(asset_id)


@router.get("/assets")
def library(
    db: DB,
    cur: Viewer,
    q: str = "",
    tag: str = "",
    usable: bool = False,
    removed: bool = False,
    kind: Literal["", "image", "music"] = "",
) -> list[AssetOut]:
    return service.library(db, q=q, tag=tag, usable_only=usable, removed=removed, kind=kind)


@router.post("/assets", status_code=201)
async def upload(
    db: DB,
    cur: Editor,
    file: Annotated[UploadFile, File()],
    origin: Annotated[str, Form()] = "own",
    licence: Annotated[str, Form()] = "",
    source_url: Annotated[str, Form()] = "",
    credit: Annotated[str, Form()] = "",
    tags: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
) -> AssetOut:
    try:
        meta = AssetMetaIn(
            origin=origin,
            licence=licence,
            source_url=source_url or None,
            credit=credit,
            tags=[t for t in tags.split(",") if t.strip()],
            description=description,
        )
    except ValidationError as e:
        field = str(e.errors()[0]["loc"][0]) if e.errors() else "file"
        raise AppError(422, "invalid", f"Check the {field.replace('_', ' ')}.") from None
    raw = await file.read(max(images.MAX_BYTES, audio_files.MAX_BYTES) + 1)
    a = service.upload(db, actor=cur.user, raw=raw, filename=file.filename or "", meta=meta)
    db.commit()
    if a.kind == "image":
        queue_screen(a.id)
    return service.out(db, a)


@router.get("/assets/{asset_id}")
def get_asset(asset_id: uuid.UUID, db: DB, cur: Viewer) -> AssetOut:
    return service.out(db, service.asset_for(db, asset_id))


def _file(key: str | None, mime: str) -> FileResponse:
    if not key or not storage().exists(key):
        raise AppError(404, "not_found", "The file is missing from storage.")
    return FileResponse(
        storage().local_path(key),
        media_type=mime,
        headers={"x-content-type-options": "nosniff", "content-security-policy": "default-src 'none'"},
    )


@router.get("/assets/{asset_id}/file")
def asset_file(asset_id: uuid.UUID, db: DB, cur: Viewer) -> FileResponse:
    a = service.asset_for(db, asset_id)
    return _file(a.path, a.mime)


@router.get("/assets/{asset_id}/thumb")
def asset_thumb(asset_id: uuid.UUID, db: DB, cur: Viewer) -> FileResponse:
    a = service.asset_for(db, asset_id)
    return _file(a.thumb_path, "image/jpeg")


@router.put("/assets/{asset_id}")
def update(asset_id: uuid.UUID, body: AssetMetaIn, db: DB, cur: Editor) -> AssetOut:
    a = service.update_meta(db, actor=cur.user, asset_id=asset_id, body=body)
    db.commit()
    return service.out(db, a)


@router.post("/assets/{asset_id}/clear")
def clear(asset_id: uuid.UUID, body: ClearIn, db: DB, cur: Clearer) -> AssetOut:
    a = service.clear_review(db, actor=cur.user, asset_id=asset_id, note=body.note)
    db.commit()
    return service.out(db, a)


@router.post("/assets/{asset_id}/rescreen", status_code=202)
def rescreen(asset_id: uuid.UUID, db: DB, cur: Editor) -> AssetOut:
    a = service.rescreen(db, actor=cur.user, asset_id=asset_id)
    db.commit()
    queue_screen(a.id)
    return service.out(db, a)


@router.post("/assets/{asset_id}/remove")
def remove(asset_id: uuid.UUID, db: DB, cur: Editor) -> AssetOut:
    a = service.remove(db, actor=cur.user, asset_id=asset_id)
    db.commit()
    return service.out(db, a)


@router.post("/assets/{asset_id}/restore")
def restore(asset_id: uuid.UUID, db: DB, cur: Editor) -> AssetOut:
    a = service.restore(db, actor=cur.user, asset_id=asset_id)
    db.commit()
    return service.out(db, a)


@router.get("/videos/{item_id}/visuals")
def visuals(item_id: uuid.UUID, db: DB, cur: Viewer) -> VisualsOut | None:
    return service.visuals(db, item_id)


@router.put("/videos/{item_id}/scenes/{scene_index}/picture")
def set_picture(
    item_id: uuid.UUID, scene_index: int, body: SceneAssetIn, db: DB, cur: Editor
) -> VisualsOut | None:
    service.assign(db, actor=cur.user, item_id=item_id, scene_index=scene_index, body=body)
    db.commit()
    return service.visuals(db, item_id)


@router.delete("/videos/{item_id}/scenes/{scene_index}/picture")
def clear_picture(item_id: uuid.UUID, scene_index: int, db: DB, cur: Editor) -> VisualsOut | None:
    service.unassign(db, actor=cur.user, item_id=item_id, scene_index=scene_index)
    db.commit()
    return service.visuals(db, item_id)


@router.post("/videos/{item_id}/suggest-pictures")
def suggest(item_id: uuid.UUID, db: DB, cur: Editor) -> SuggestResult:
    result = service.suggest(db, actor=cur.user, item_id=item_id)
    db.commit()
    return result


@router.post("/videos/{item_id}/scenes/{scene_index}/make-picture", status_code=202)
def make_picture(item_id: uuid.UUID, scene_index: int, db: DB, cur: Editor) -> VisualsOut | None:
    from aimantra.assets import pictures

    req = pictures.request(db, actor=cur.user, item_id=item_id, scene_index=scene_index)
    db.commit()
    queue_picture(req.id)
    return service.visuals(db, item_id)
