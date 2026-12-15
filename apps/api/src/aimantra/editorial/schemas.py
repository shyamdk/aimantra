"""API shapes for scripts, versions, approvals, comments, notifications and the board (F6)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from aimantra.editorial.models import Decision, ItemStatus


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class VersionIn(_In):
    """An edited storyboard. based_on_version_id is the version the editor started from: if someone saved
    a newer one meanwhile, both are kept and the answer shows what the other person changed."""

    payload: dict[str, Any]
    based_on_version_id: uuid.UUID
    change: str = Field(default="", max_length=200)


class SceneRewriteIn(_In):
    based_on_version_id: uuid.UUID
    scene_index: int = Field(ge=0)
    request: str = Field(default="", max_length=1000)


class DecisionIn(_In):
    payload_hash: str = Field(min_length=64, max_length=64)  # what the reviewer saw
    notes: str = Field(default="", max_length=2000)


class CommentIn(_In):
    body: str = Field(min_length=1, max_length=4000)
    scene_index: int | None = Field(default=None, ge=0)


class AssignIn(_In):
    assignee_id: uuid.UUID | None


class Flag(BaseModel):
    kind: str
    scene: int | None
    message: str


class ApprovalOut(BaseModel):
    id: uuid.UUID
    decision: Decision
    notes: str
    decided_by: uuid.UUID
    decided_by_name: str
    decided_at: datetime
    self_approval: bool
    subject_hash: str


class VersionSummary(BaseModel):
    id: uuid.UUID
    number: int
    change: str
    author_name: str  # "AI (requested by …)" for drafts
    created_at: datetime
    approval: ApprovalOut | None


class VersionOut(BaseModel):
    id: uuid.UUID
    number: int
    parent_id: uuid.UUID | None
    based_on_version_id: uuid.UUID | None
    pack_id: uuid.UUID | None
    payload: dict[str, Any]
    payload_hash: str
    change: str
    model: str
    prompt_version: str
    author_id: uuid.UUID | None
    requested_by: uuid.UUID
    author_name: str
    created_at: datetime
    flags: list[Flag]
    safety_status: str | None
    safety_reason: str | None
    cost_inr: Decimal
    estimated_seconds: float
    approval: ApprovalOut | None  # the latest decision on this exact version
    is_latest: bool


class SaveResult(BaseModel):
    version: VersionOut
    stale: bool = False  # it was based on an older version
    others_changes: list[dict[str, Any]] = []  # what was changed since the editor's base


class CommentOut(BaseModel):
    id: uuid.UUID
    subject_id: uuid.UUID
    version_number: int | None
    scene_index: int | None
    author_id: uuid.UUID
    author_name: str
    body: str
    created_at: datetime
    resolved_by_name: str | None
    resolved_at: datetime | None


class NotificationOut(BaseModel):
    id: uuid.UUID
    kind: str
    text: str
    item_id: uuid.UUID | None
    created_at: datetime
    read_at: datetime | None


class Progress(BaseModel):
    """Where the video is and whose move it is (see editorial.progress)."""

    step: int  # index into steps
    steps: list[str]
    who: Literal["studio", "you", "others", "problem"]
    text: str
    busy: bool  # studio is working on it: the board refreshes itself


class BoardCard(BaseModel):
    id: uuid.UUID
    working_title: str
    status: ItemStatus
    origin: str
    assignee_id: uuid.UUID | None
    assignee_name: str | None
    created_by_name: str
    updated_at: datetime
    latest_version: int | None
    flags: int
    open_comments: int
    progress: Progress


class ScriptState(BaseModel):
    """The script part of the video page."""

    status: ItemStatus
    drafting: bool
    draft_error: str | None
    can_draft: bool
    versions: list[VersionSummary]
    latest: VersionOut | None
    claims: dict[str, dict[str, Any]]  # claim id → {text, status, position} for the latest pack
    comments: list[CommentOut]
    approval_rule: bool


class Member(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    role: str
