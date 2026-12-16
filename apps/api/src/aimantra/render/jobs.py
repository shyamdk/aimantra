"""Background job for video renders (F9). One render at a time (the lock, docs/03 §9.4): a render uses
every CPU core it is given and a lot of memory, so two people's renders wait in line."""

from __future__ import annotations

import uuid

from procrastinate.exceptions import AlreadyEnqueued

from aimantra.core.db import session_factory
from aimantra.render import service
from aimantra.worker import app


def queue_render(render_id: uuid.UUID) -> bool:
    try:
        make.configure(queueing_lock=f"render-{render_id}").defer(render_id=str(render_id))
    except AlreadyEnqueued:
        return False
    return True


@app.task(name="render.make", queue="default", lock="render-make")
def make(render_id: str) -> str:
    with session_factory()() as db:
        return service.generate(db, uuid.UUID(render_id))
