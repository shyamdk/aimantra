"""Voice and audio endpoints (F8). Thin: each checks one permission and calls the service."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from aimantra.audio import service
from aimantra.audio.schemas import AudioOut, AudioRequest, TrackOut, VoiceOut
from aimantra.core import queue
from aimantra.core.errors import AppError
from aimantra.core.storage import storage
from aimantra.identity.deps import DB, require
from aimantra.identity.permissions import Permission
from aimantra.identity.service import Current

router = APIRouter(prefix="/api")

Viewer = Annotated[Current, Depends(require(Permission.videos_view))]
Editor = Annotated[Current, Depends(require(Permission.audio_edit))]
ChannelViewer = Annotated[Current, Depends(require(Permission.channel_view))]


def queue_generate(track_id: uuid.UUID) -> bool:
    """Queue the voice-over job (after the commit). The jobs module is imported late: see core.queue."""
    from aimantra.audio import jobs

    queue.job_app()
    return jobs.queue_generate(track_id)


@router.get("/voices")
def list_voices(cur: ChannelViewer) -> list[VoiceOut]:
    return service.voices()


@router.get("/videos/{item_id}/audio")
def audio(item_id: uuid.UUID, db: DB, cur: Viewer) -> AudioOut | None:
    return service.view(db, item_id)


@router.post("/videos/{item_id}/audio", status_code=202)
def make_audio(item_id: uuid.UUID, body: AudioRequest, db: DB, cur: Editor) -> TrackOut:
    t = service.request(db, actor=cur.user, item_id=item_id, body=body)
    db.commit()
    queue_generate(t.id)
    return service.track_out(db, t)


def _wav(key: str | None) -> FileResponse:
    if not key or not storage().exists(key):
        raise AppError(404, "not_found", "The audio file isn't there.")
    return FileResponse(
        storage().local_path(key),
        media_type="audio/wav",
        headers={"x-content-type-options": "nosniff", "content-security-policy": "default-src 'none'"},
    )


@router.get("/audio/{track_id}/voice")
def voice_file(track_id: uuid.UUID, db: DB, cur: Viewer) -> FileResponse:
    return _wav(service.track_for(db, track_id).path)


@router.get("/audio/{track_id}/mix")
def mix_file(track_id: uuid.UUID, db: DB, cur: Viewer) -> FileResponse:
    return _wav(service.track_for(db, track_id).mix_path)
