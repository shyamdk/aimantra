"""Shapes for research: what the AI returns, and the API's requests and responses."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from aimantra.editorial.models import ItemStatus
from aimantra.research.models import ClaimStatus, PackStatus

Kind = Literal["number", "date", "name", "fact"]

# ---------------------------------------------------------------- the AI's answer


class AISource(BaseModel):
    url: str
    publisher: str
    published_at: str  # YYYY-MM-DD or empty
    quote: str


class AIClaim(BaseModel):
    text: str
    kind: Kind
    status: Literal["verified", "single_source", "disputed"]
    notes: str
    sources: list[AISource]


class ResearchOut(BaseModel):
    summary: str
    claims: list[AIClaim]
    open_questions: list[str]


# ---------------------------------------------------------------- API


class SourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    url: str = Field(min_length=1, max_length=2000)
    publisher: str = Field(default="", max_length=120)
    published_at: date | None = None
    quote: str = Field(default="", max_length=500)

    @field_validator("url")
    @classmethod
    def _web(cls, v: str) -> str:
        p = urlsplit(v)
        if p.scheme not in ("http", "https") or not p.hostname:
            raise ValueError("must be a web address starting with https://")
        return v


class ClaimIn(BaseModel):
    """A claim an editor adds or changes. Its status follows from its sources (two independent ones
    make it verified) unless the editor marks it disputed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=3, max_length=1000)
    kind: Kind = "fact"
    notes: str = Field(default="", max_length=1000)
    disputed: bool = False
    sources: list[SourceIn] = Field(min_length=1, max_length=10)


class SourceOut(BaseModel):
    id: uuid.UUID
    url: str
    publisher: str
    published_at: date | None
    quote: str


class ClaimOut(BaseModel):
    id: uuid.UUID
    position: int
    text: str
    kind: str
    status: ClaimStatus
    notes: str
    added_by: uuid.UUID | None
    edited_by: uuid.UUID | None
    sources: list[SourceOut]
    independent_sources: int


class ArticleOut(BaseModel):
    url: str
    final_url: str
    origin: str
    publisher: str
    title: str
    published_at: date | None
    status: str
    note: str
    chars: int


class PackOut(BaseModel):
    id: uuid.UUID
    number: int
    status: PackStatus
    model: str
    prompt_version: str
    summary: str
    open_questions: list[str]
    error: str | None
    safety_status: str | None
    safety_reason: str | None
    requested_by: uuid.UUID
    requested_by_name: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    cost_inr: Decimal
    web_searches: int
    articles: list[ArticleOut]
    claims: list[ClaimOut]
    counts: dict[str, int]


class PackSummary(BaseModel):
    id: uuid.UUID
    number: int
    status: PackStatus
    created_at: datetime
    cost_inr: Decimal


class VideoDetail(BaseModel):
    id: uuid.UUID
    working_title: str
    status: ItemStatus
    origin: str
    story_id: uuid.UUID
    brief: dict[str, Any] | None
    angle_note: str | None
    created_by_name: str
    created_at: datetime
    safety_status: str | None
    packs: list[PackSummary]
    pack: PackOut | None  # the latest
    cost_inr: Decimal  # every AI call for this video so far
