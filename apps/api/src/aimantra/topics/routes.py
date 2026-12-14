"""Topic inbox and video endpoints (F4). Thin: each checks one permission and calls the service."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from aimantra.core import costs
from aimantra.core.errors import AppError
from aimantra.identity.deps import DB, require
from aimantra.identity.permissions import Permission
from aimantra.identity.service import Current
from aimantra.research import routes as research_routes
from aimantra.research import service as research_service
from aimantra.topics import service
from aimantra.topics.schemas import (
    Brief,
    PromptCreate,
    PromptResult,
    SpendOut,
    StatusChange,
    TopicOut,
    VideoOut,
)
from aimantra.trends.fetch import system_resolver

router = APIRouter(prefix="/api")

Viewer = Annotated[Current, Depends(require(Permission.stories_view))]
Actor = Annotated[Current, Depends(require(Permission.stories_act))]
VideoViewer = Annotated[Current, Depends(require(Permission.videos_view))]
SettingsViewer = Annotated[Current, Depends(require(Permission.settings_view))]

RESOLVER = system_resolver  # replaced in tests: no live DNS


@router.get("/topics")
def list_topics(
    db: DB,
    cur: Viewer,
    view: service.View = "trending",
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[TopicOut]:
    out = service.list_topics(db, view=view, limit=limit)
    db.commit()  # keeps a re-rank after a weights change
    return out


@router.get("/topics/{story_id}")
def get_topic(story_id: uuid.UUID, db: DB, cur: Viewer) -> TopicOut:
    return service.topic(db, story_id)


@router.post("/topics/{story_id}/status")
def set_status(story_id: uuid.UUID, body: StatusChange, db: DB, cur: Actor) -> TopicOut:
    s = service.set_status(db, actor=cur.user, story_id=story_id, body=body)
    db.commit()
    return service.topic(db, s.id)


@router.put("/topics/{story_id}/brief")
def update_brief(story_id: uuid.UUID, body: Brief, db: DB, cur: Actor) -> TopicOut:
    s = service.update_brief(db, actor=cur.user, story_id=story_id, brief=body)
    db.commit()
    return service.topic(db, s.id)


@router.post("/topics/{story_id}/generate", status_code=201)
def generate(story_id: uuid.UUID, db: DB, cur: Actor) -> TopicOut:
    item, verdict = service.generate(db, actor=cur.user, story_id=story_id)
    db.commit()  # the safety check and its cost are kept, blocked or not
    if item is None:
        raise AppError(409, "safety_block", f"Blocked by the safety check: {verdict.reason}")
    pack = research_service.latest_pack(db, item.id)
    if pack is not None:
        research_routes.queue_pack(pack.id)
    return service.topic(db, story_id)


@router.post("/topic-prompts", status_code=201)
def create_prompt(body: PromptCreate, db: DB, cur: Actor) -> PromptResult:
    out = service.create_prompt(db, actor=cur.user, body=body, resolver=RESOLVER)
    db.commit()
    return out


@router.get("/videos")
def list_videos(db: DB, cur: VideoViewer) -> list[VideoOut]:
    return service.list_videos(db)


@router.get("/spend")
def spend(db: DB, cur: SettingsViewer) -> SpendOut:
    return SpendOut(month_spend_inr=costs.month_spend_inr(db), monthly_cap_inr=costs.monthly_cap_inr(db))
