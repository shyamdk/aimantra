"""Background jobs for the asset library (F7): the image safety screen and Make picture (D34)."""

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


def queue_picture(request_id: uuid.UUID) -> bool:
    try:
        make_picture.configure(queueing_lock=f"picture-{request_id}").defer(request_id=str(request_id))
    except AlreadyEnqueued:
        return False
    return True


# One picture at a time: the model takes most of the Mac's graphics memory.
@app.task(name="assets.make_picture", queue="default", lock="picture-make")
def make_picture(request_id: str) -> str:
    from aimantra.assets import pictures

    with session_factory()() as db:
        outcome, asset_id = pictures.generate(db, uuid.UUID(request_id))
    if asset_id is not None:
        queue_screen(asset_id)
    return outcome
