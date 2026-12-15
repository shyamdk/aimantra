"""Background job for voice and audio (F8). One voice-over at a time (the lock): the local voice uses
the worker's CPU and memory, and the music mix holds the whole track in memory."""

from __future__ import annotations

import uuid

from procrastinate.exceptions import AlreadyEnqueued

from aimantra.audio import service
from aimantra.core.db import session_factory
from aimantra.worker import app


def queue_generate(track_id: uuid.UUID) -> bool:
    try:
        generate.configure(queueing_lock=f"audio-{track_id}").defer(track_id=str(track_id))
    except AlreadyEnqueued:
        return False
    return True


@app.task(name="audio.generate", queue="default", lock="audio-generate")
def generate(track_id: str) -> str:
    with session_factory()() as db:
        return service.generate(db, uuid.UUID(track_id))
