"""Script, version, approval, comment, board and notification endpoints (F6). Thin: each checks one
permission and calls the service."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from aimantra.core import queue
from aimantra.editorial import service
from aimantra.editorial.models import Decision
from aimantra.editorial.schemas import (
    AssignIn,
    BoardCard,
    CommentIn,
    DecisionIn,
    Member,
    NotificationOut,
    SaveResult,
    SceneRewriteIn,
    ScriptState,
    VersionIn,
    VersionOut,
)
from aimantra.identity.deps import DB, require
from aimantra.identity.permissions import Permission
from aimantra.identity.service import Current

router = APIRouter(prefix="/api")

Viewer = Annotated[Current, Depends(require(Permission.videos_view))]
Editor = Annotated[Current, Depends(require(Permission.scripts_edit))]
Approver = Annotated[Current, Depends(require(Permission.scripts_approve))]
Self = Annotated[Current, Depends(require(Permission.self))]


def queue_draft(item_id: uuid.UUID) -> bool:
    """Queue the draft job after the commit. The jobs module is imported late: see core.queue."""
    from aimantra.editorial import jobs

    queue.job_app()
    return jobs.queue_draft(item_id)


@router.get("/board")
def board(db: DB, cur: Viewer) -> list[BoardCard]:
    return service.board(db, cur.user)


@router.get("/catalog")
def catalog(cur: Viewer) -> dict[str, Any]:
    """What the renderer can draw: the choices the script editor offers."""
    from aimantra.editorial import storyboard

    return {k: v for k, v in storyboard.catalog().items() if k != "about"}


@router.get("/team")
def team(db: DB, cur: Editor) -> list[Member]:
    return service.members(db)


@router.get("/videos/{item_id}/script")
def script(item_id: uuid.UUID, db: DB, cur: Viewer) -> ScriptState:
    return service.script_state(db, item_id)


@router.post("/videos/{item_id}/script/draft", status_code=202)
def draft(item_id: uuid.UUID, db: DB, cur: Editor) -> ScriptState:
    service.request_draft(db, actor=cur.user, item=service.item_for(db, item_id))
    db.commit()
    queue_draft(item_id)
    return service.script_state(db, item_id)


@router.post("/videos/{item_id}/versions", status_code=201)
def save(item_id: uuid.UUID, body: VersionIn, db: DB, cur: Editor) -> SaveResult:
    out = service.save_version(db, actor=cur.user, item_id=item_id, body=body)
    db.commit()
    return out


@router.post("/videos/{item_id}/rewrite-scene", status_code=201)
def rewrite_scene(item_id: uuid.UUID, body: SceneRewriteIn, db: DB, cur: Editor) -> SaveResult:
    out = service.rewrite_scene(db, actor=cur.user, item_id=item_id, body=body)
    db.commit()
    return out


@router.patch("/videos/{item_id}")
def assign(item_id: uuid.UUID, body: AssignIn, db: DB, cur: Editor) -> BoardCard:
    service.assign(db, actor=cur.user, item_id=item_id, assignee_id=body.assignee_id)
    db.commit()
    return next(c for c in service.board(db, cur.user) if c.id == item_id)


@router.get("/versions/{version_id}")
def version(version_id: uuid.UUID, db: DB, cur: Viewer) -> VersionOut:
    return service.version_out(db, service.version_for(db, version_id))


@router.get("/versions/{version_id}/diff")
def diff(
    version_id: uuid.UUID, db: DB, cur: Viewer, against: Annotated[uuid.UUID | None, Query()] = None
) -> list[dict[str, Any]]:
    return service.version_diff(db, version_id, against)


@router.post("/versions/{version_id}/approve")
def approve(version_id: uuid.UUID, body: DecisionIn, db: DB, cur: Approver) -> ScriptState:
    v = service.version_for(db, version_id)
    service.decide(db, actor=cur.user, version_id=version_id, decision=Decision.approved, body=body)
    db.commit()
    return service.script_state(db, v.item_id)


@router.post("/versions/{version_id}/reject")
def reject(version_id: uuid.UUID, body: DecisionIn, db: DB, cur: Approver) -> ScriptState:
    v = service.version_for(db, version_id)
    service.decide(db, actor=cur.user, version_id=version_id, decision=Decision.rejected, body=body)
    db.commit()
    return service.script_state(db, v.item_id)


@router.post("/versions/{version_id}/comments", status_code=201)
def comment(version_id: uuid.UUID, body: CommentIn, db: DB, cur: Editor) -> ScriptState:
    v = service.version_for(db, version_id)
    service.add_comment(db, actor=cur.user, version_id=version_id, body=body)
    db.commit()
    return service.script_state(db, v.item_id)


@router.post("/comments/{comment_id}/resolve")
def resolve(comment_id: uuid.UUID, db: DB, cur: Editor) -> ScriptState:
    c = service.resolve_comment(db, actor=cur.user, comment_id=comment_id)
    db.commit()
    return service.script_state(db, c.item_id)


class Unread(BaseModel):
    unread: int


class ReadIn(BaseModel):
    ids: list[uuid.UUID] | None = None


@router.get("/notifications")
def notifications(db: DB, cur: Self) -> list[NotificationOut]:
    return service.notifications(db, cur.user)


@router.get("/notifications/unread")
def unread(db: DB, cur: Self) -> Unread:
    return Unread(unread=service.unread(db, cur.user))


@router.post("/notifications/read")
def read(body: ReadIn, db: DB, cur: Self) -> Unread:
    service.mark_read(db, cur.user, body.ids)
    db.commit()
    return Unread(unread=service.unread(db, cur.user))
