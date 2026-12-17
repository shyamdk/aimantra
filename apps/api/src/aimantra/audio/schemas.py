"""API shapes for voice and audio (F8)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AudioRequest(Strict):
    music_asset_id: uuid.UUID | None = None
    redo_scene: int | None = Field(default=None, ge=0, description="re-take just this scene (0-based)")


class WordOut(BaseModel):
    w: str
    s: int
    e: int
    scene: int


class TrackScene(BaseModel):
    index: int
    text: str
    spoken: str
    start_ms: int
    end_ms: int
    characters: int
    new: bool  # made for this track (not reused from an earlier one)


class TrackOut(BaseModel):
    id: uuid.UUID
    number: int
    version_id: uuid.UUID
    status: str
    provider: str
    voice_id: str
    voice_label: str
    redo_scene: int | None
    music_asset_id: uuid.UUID | None
    music_name: str | None
    duration_ms: int | None
    lufs: float | None
    true_peak: float | None
    mix_lufs: float | None
    mix_true_peak: float | None
    loudness_ok: bool | None  # None until ready
    has_mix: bool
    scenes: list[TrackScene]
    words: list[WordOut]
    cost_inr: float
    error: str | None
    created_by: uuid.UUID
    created_by_name: str
    created_at: datetime
    finished_at: datetime | None


class TrackBrief(BaseModel):
    id: uuid.UUID
    number: int
    version_number: int
    status: str
    voice_label: str
    redo_scene: int | None
    music_name: str | None
    cost_inr: float
    created_by_name: str
    created_at: datetime


class SceneLine(BaseModel):
    index: int
    narration: str
    spoken: str  # after the pronunciation list


class AudioOut(BaseModel):
    version_id: uuid.UUID
    version_number: int
    editable: bool
    why_not: str | None
    voice_id: str
    voice_label: str
    voice_paid: bool
    setup_problem: str | None  # what to install before a voice-over can be made
    scenes: list[SceneLine]
    track: TrackOut | None  # the newest track for this version
    history: list[TrackBrief]
    target_lufs: float
    tolerance: float
    target_seconds: int  # the script's length target (the channel's if it has none), as the render check uses


class VoiceOut(BaseModel):
    id: str
    name: str
    accent: str
    gender: str
    paid: bool
