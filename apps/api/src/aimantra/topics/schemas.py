"""Request and response shapes for the topic inbox (F4)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from aimantra.channels.options import VisualStyle
from aimantra.editorial.models import ItemStatus
from aimantra.trends.models import StoryStatus
from aimantra.trends.schemas import StoryOut

SECONDS_MIN, SECONDS_MAX = 15, 180
MAX_LINKS = 5


MAX_IMAGES = 6  # images attached to one prompt (F7)


class PromptOptions(BaseModel):
    """Overrides of the channel's defaults for this one video."""

    model_config = ConfigDict(extra="forbid")

    style: VisualStyle | None = None
    target_seconds: int | None = Field(default=None, ge=SECONDS_MIN, le=SECONDS_MAX)
    tone: str | None = Field(default=None, max_length=200)


class PromptCreate(BaseModel):
    """The prompt is stored exactly as typed (no trimming)."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=3, max_length=2000)
    options: PromptOptions = Field(default_factory=PromptOptions)
    source_urls: list[str] = Field(default_factory=list, max_length=MAX_LINKS)
    asset_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_IMAGES)  # uploaded first (F7)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if len(v.strip()) < 3:
            raise ValueError("must be at least 3 characters")
        return v

    @field_validator("source_urls")
    @classmethod
    def _links(cls, v: list[str]) -> list[str]:
        out = [u.strip() for u in v if u.strip()]
        for u in out:
            if len(u) > 2000:
                raise ValueError("each link must be at most 2000 characters")
        return out


class Brief(BaseModel):
    """The editable topic brief (docs/03 §7.1 step 3)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=120)
    angle: str = Field(default="", max_length=1000)
    key_questions: list[str] = Field(default_factory=list, max_length=8)
    style: VisualStyle
    target_seconds: int = Field(ge=SECONDS_MIN, le=SECONDS_MAX)
    tone: str = Field(default="", max_length=200)

    @field_validator("key_questions")
    @classmethod
    def _questions(cls, v: list[str]) -> list[str]:
        out = [q.strip() for q in v if q.strip()]
        if any(len(q) > 300 for q in out):
            raise ValueError("each question must be at most 300 characters")
        return out


class TopicBriefOut(BaseModel):
    """What the AI returns for a prompt."""

    title: str
    angle: str
    key_questions: list[str]
    fit: float = Field(ge=0, le=1)
    fit_reason: str


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: Literal["new", "shortlisted", "rejected", "picked"]
    angle_note: str | None = Field(default=None, max_length=1000)


class ScoreOut(BaseModel):
    total: float
    weights_version: str
    components: dict[str, Any]
    reason: str
    flags: dict[str, Any]
    model: str
    cost_inr: Decimal


class PromptInfo(BaseModel):
    id: uuid.UUID
    text: str
    options: dict[str, Any]
    source_urls: list[str]
    asset_ids: list[str] = []
    author_id: uuid.UUID
    author_name: str
    created_at: datetime
    brief_model: str
    fit: float | None
    fit_reason: str
    cost_inr: Decimal


class TopicOut(StoryOut):
    status: StoryStatus
    angle_note: str | None
    brief: dict[str, Any] | None
    safety_status: str | None
    safety_reason: str | None
    score: ScoreOut | None
    prompt: PromptInfo | None
    content_item_id: uuid.UUID | None


class PromptResult(BaseModel):
    prompt_id: uuid.UUID
    safety_status: str
    safety_reason: str
    blocked: bool
    topic: TopicOut | None  # None when blocked
    note: str = ""  # e.g. the brief couldn't be written and a plain one was used
    cost_inr: Decimal


class VideoOut(BaseModel):
    id: uuid.UUID
    working_title: str
    status: ItemStatus
    origin: str  # trend / prompt
    story_id: uuid.UUID
    created_by: uuid.UUID
    created_by_name: str
    created_at: datetime
    safety_status: str | None


class SpendOut(BaseModel):
    month_spend_inr: Decimal
    monthly_cap_inr: int
