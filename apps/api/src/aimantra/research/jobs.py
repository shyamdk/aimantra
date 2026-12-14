"""Background research job (procrastinate). One pack at a time across the team (`lock`), at most one
waiting per pack (`queueing_lock`)."""

from __future__ import annotations

import uuid

from procrastinate.exceptions import AlreadyEnqueued
from sqlalchemy.orm import Session

from aimantra.core.db import session_factory
from aimantra.editorial.models import ContentItem
from aimantra.research import service
from aimantra.research.models import PackStatus, ResearchPack
from aimantra.trends.fetch import SafeFetcher
from aimantra.worker import app


def queue_pack(pack_id: uuid.UUID) -> bool:
    """Queue the research job. Call after the pack is committed."""
    try:
        run_pack.configure(queueing_lock=f"research-{pack_id}").defer(pack_id=str(pack_id))
    except AlreadyEnqueued:
        return False
    return True


@app.task(name="research.run_pack", queue="default", lock="research")
def run_pack(pack_id: str) -> str:
    with session_factory()() as db, SafeFetcher() as fetcher:
        status = service.run_pack(db, uuid.UUID(pack_id), fetcher)
        if status == PackStatus.ready:
            then_draft(db, uuid.UUID(pack_id))
        return status.value


def then_draft(db: Session, pack_id: uuid.UUID) -> bool:
    """The chain (docs/02 F4): research ready → the AI draft script, for a video that has no script yet.
    A rerun of research on a video with a script leaves the script alone (the editor drafts again)."""
    from aimantra.editorial import jobs as editorial_jobs
    from aimantra.editorial import service as editorial

    pack = db.get(ResearchPack, pack_id)
    item = db.get(ContentItem, pack.content_item_id) if pack else None
    if item is None or editorial.latest_version(db, item.id) is not None or not editorial.can_draft(db, item):
        return False
    editorial.request_draft(db, actor=None, item=item)
    db.commit()
    return editorial_jobs.queue_draft(item.id)
