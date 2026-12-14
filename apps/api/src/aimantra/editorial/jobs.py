"""Background job for the AI script draft (procrastinate): one at a time, at most one waiting per video."""

from __future__ import annotations

import uuid

from procrastinate.exceptions import AlreadyEnqueued

from aimantra.core.db import session_factory
from aimantra.editorial import service
from aimantra.worker import app


def queue_draft(item_id: uuid.UUID) -> bool:
    """Queue the draft job. Call after the item's draft_status = queued is committed."""
    try:
        draft.configure(queueing_lock=f"draft-{item_id}").defer(item_id=str(item_id))
    except AlreadyEnqueued:
        return False
    return True


@app.task(name="script.draft", queue="default", lock="script-draft")
def draft(item_id: str) -> str:
    with session_factory()() as db:
        return service.draft(db, uuid.UUID(item_id))
