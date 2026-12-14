"""Trend source and story endpoints (F3). Thin: each checks one permission and calls the service."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from aimantra.core import queue
from aimantra.identity.deps import DB, require
from aimantra.identity.permissions import Permission
from aimantra.identity.service import Current, record
from aimantra.trends import service
from aimantra.trends.schemas import QueuedOut, SourceCreate, SourceOut, SourceUpdate, StoryOut

router = APIRouter(prefix="/api")

Viewer = Annotated[Current, Depends(require(Permission.sources_view))]
Manager = Annotated[Current, Depends(require(Permission.sources_manage))]
Fetcher = Annotated[Current, Depends(require(Permission.sources_fetch))]
StoryViewer = Annotated[Current, Depends(require(Permission.stories_view))]


def _queue(ids: list[uuid.UUID]) -> QueuedOut:
    from aimantra.trends import jobs

    queue.job_app()
    added = sum(jobs.queue_fetch(i) for i in ids)
    return QueuedOut(queued=added, already_queued=len(ids) - added)


@router.get("/trend-sources")
def list_sources(db: DB, cur: Viewer) -> list[SourceOut]:
    return service.list_sources(db)


@router.post("/trend-sources", status_code=201)
def create_source(body: SourceCreate, db: DB, cur: Manager) -> SourceOut:
    s = service.create_source(db, actor=cur.user, body=body)
    db.commit()
    return service.source_out(db, s)


@router.patch("/trend-sources/{source_id}")
def update_source(source_id: uuid.UUID, body: SourceUpdate, db: DB, cur: Manager) -> SourceOut:
    s = service.update_source(db, actor=cur.user, source_id=source_id, body=body)
    db.commit()
    return service.source_out(db, s)


@router.delete("/trend-sources/{source_id}", status_code=204)
def delete_source(source_id: uuid.UUID, db: DB, cur: Manager) -> Response:
    service.delete_source(db, actor=cur.user, source_id=source_id)
    db.commit()
    return Response(status_code=204)


@router.post("/trend-sources/{source_id}/fetch", status_code=202)
def fetch_one(source_id: uuid.UUID, db: DB, cur: Fetcher) -> QueuedOut:
    """Fetch now, even if the source is turned off (useful to try a new feed before enabling it)."""
    s = service.get_source(db, source_id)
    out = _queue([s.id])
    record(
        db,
        "source.fetch_requested",
        actor=cur.user,
        subject_type="trend_source",
        subject_id=s.id,
        data={"name": s.name},
    )
    db.commit()
    return out


@router.post("/trend-sources/fetch-all", status_code=202)
def fetch_all(db: DB, cur: Fetcher) -> QueuedOut:
    ids = [s.id for s in service.list_sources(db) if s.enabled]
    out = _queue(ids)
    record(
        db,
        "source.fetch_requested",
        actor=cur.user,
        subject_type="trend_source",
        data={"all": True, "sources": len(ids)},
    )
    db.commit()
    return out


@router.get("/stories")
def list_stories(
    db: DB,
    cur: StoryViewer,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    since_hours: Annotated[int | None, Query(ge=1, le=24 * 30)] = None,
) -> list[StoryOut]:
    return service.list_stories(db, limit=limit, since_hours=since_hours)
