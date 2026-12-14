"""Background jobs for the asset library (F7): the image safety screen."""

from __future__ import annotations

import uuid

from procrastinate.exceptions import AlreadyEnqueued

from aimantra.assets import service
from aimantra.core.db import session_factory
from aimantra.worker import app


def queue_screen(asset_id: uuid.UUID) -> bool:
    try:
        screen.configure(queueing_lock=f"asset-screen-{asset_id}").defer(asset_id=str(asset_id))
    except AlreadyEnqueued:
        return False
    return True


@app.task(name="assets.screen", queue="default", lock="asset-screen")
def screen(asset_id: str) -> str:
    with session_factory()() as db:
        return service.screen(db, uuid.UUID(asset_id))
