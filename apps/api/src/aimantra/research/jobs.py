"""Background research job (procrastinate). One pack at a time across the team (`lock`), at most one
waiting per pack (`queueing_lock`)."""

from __future__ import annotations

import uuid

from procrastinate.exceptions import AlreadyEnqueued

from aimantra.core.db import session_factory
from aimantra.research import service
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
        return service.run_pack(db, uuid.UUID(pack_id), fetcher).value
