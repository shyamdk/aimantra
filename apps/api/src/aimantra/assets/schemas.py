"""Request and response shapes for the asset library (F7)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl

OriginName = Literal["own", "licensed", "public_domain", "generated"]


class AssetMetaIn(BaseModel):
    origin: OriginName = "own"
    licence: str = Field("", max_length=255)
    source_url: HttpUrl | None = None
    credit: str = Field("", max_length=255)
    tags: list[str] = Field(default_factory=list, max_length=20)
    description: str = Field("", max_length=2000)


class AssetOut(BaseModel):
    id: uuid.UUID
    kind: str
    mime: str
    width: int | None
    height: int | None
    duration_ms: int | None = None
    bytes: int
    filename: str
    origin: OriginName
    licence: str
    source_url: str | None
    credit: str
    tags: list[str]
    description: str
    safety_status: str
    safety_reason: str | None
    provenance_ok: bool
    provenance_problem: str | None
    usable: bool
    uploaded_by: uuid.UUID
    uploaded_by_name: str
    created_at: datetime
    removed: bool
    used_in: int  # scenes using it


class Crop(BaseModel):
    x: float = Field(0.5, ge=0, le=1)
    y: float = Field(0.5, ge=0, le=1)
    zoom: float = Field(1.0, ge=1, le=3)


class SceneAssetIn(BaseModel):
    asset_id: uuid.UUID
    crop: Crop = Field(default_factory=Crop)


class SceneVisual(BaseModel):
    scene_index: int
    style: str
    narration: str
    hint: str
    needs_picture: bool
    asset: AssetOut | None
    crop: Crop | None


class VisualsOut(BaseModel):
    version_id: uuid.UUID
    version_number: int
    editable: bool
    why_not: str | None
    scenes: list[SceneVisual]
    prompt_asset_ids: list[uuid.UUID]  # images attached to the prompt that started this video


class Suggestion(BaseModel):
    scene_index: int
    asset_ref: str = Field(description="One of the refs given, such as a3")
    fit: int = Field(ge=1, le=5)
    reason: str


class SuggestionsOut(BaseModel):
    suggestions: list[Suggestion]


class SuggestionOut(BaseModel):
    scene_index: int
    asset: AssetOut
    fit: int
    reason: str


class SuggestResult(BaseModel):
    suggestions: list[SuggestionOut]
    considered: int
    cost_inr: float
