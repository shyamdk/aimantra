"""API shapes for video renders (F9)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class CheckOut(BaseModel):
    key: str
    label: str
    ok: bool
    value: str
    expected: str
    reason: str | None


class RenderOut(BaseModel):
    id: uuid.UUID
    number: int
    version_id: uuid.UUID
    version_number: int
    status: str
    queue_position: int | None  # 1 = next; None unless queued
    inputs_hash: str
    renderer_version: str
    concurrency: int | None
    sha256: str | None
    bytes: int | None
    duration_ms: int | None
    render_ms: int | None
    checks: list[CheckOut]
    checks_ok: bool | None
    error: str | None
    has_file: bool
    created_by_name: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class RenderBrief(BaseModel):
    id: uuid.UUID
    number: int
    version_number: int
    status: str
    checks_ok: bool | None
    render_ms: int | None
    created_by_name: str
    created_at: datetime


class VideoOut(BaseModel):
    version_id: uuid.UUID
    version_number: int
    can_render: bool
    why_not: str | None  # what has to happen first, in words
    setup_problem: str | None  # the renderer isn't reachable
    target_seconds: int
    render: RenderOut | None  # the latest render of the current script version
    stale: bool  # the voice-over, pictures or channel style changed since that render
    history: list[RenderBrief]


class RenderRequestOut(BaseModel):
    render: RenderOut
    reused: bool  # an identical render already existed; nothing new was made
