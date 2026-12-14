"""Background jobs for trend sources (procrastinate).

`trends.dispatch` runs every 5 minutes and queues a fetch for each enabled source that is due.
`trends.fetch_source` fetches one source; the queueing lock keeps at most one waiting per source."""

from __future__ import annotations

import uuid
from typing import Any

from procrastinate.exceptions import AlreadyEnqueued

from aimantra.core.db import session_factory, utcnow
from aimantra.trends import service
from aimantra.trends.fetch import SafeFetcher
from aimantra.worker import app


def queue_fetch(source_id: uuid.UUID) -> bool:
    """Queue one fetch. False when a fetch for this source is already waiting."""
    try:
        fetch_source.configure(queueing_lock=f"trend-source-{source_id}").defer(source_id=str(source_id))
    except AlreadyEnqueued:
        return False
    return True


@app.periodic(cron="*/5 * * * *", periodic_id="trends-dispatch")
@app.task(name="trends.dispatch", queue="default")
def dispatch(timestamp: int) -> int:
    with session_factory()() as db:
        due = [s.id for s in service.due_sources(db, utcnow())]
    return sum(queue_fetch(sid) for sid in due)


@app.task(name="trends.fetch_source", queue="default")
def fetch_source(source_id: str) -> dict[str, Any]:
    with session_factory()() as db, SafeFetcher() as fetcher:
        return service.fetch_source(db, uuid.UUID(source_id), fetcher).as_dict()
