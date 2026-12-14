"""Request and response shapes for trend sources and stories."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal
from urllib.parse import parse_qsl, urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from aimantra.trends.models import SourceKind, StoryOrigin, StoryStatus

Tier = Literal[1, 2, 3]
POLL_MIN, POLL_MAX = 60, 1440  # docs/02 F3: every 1 to 3 hours; at most daily


class SourceFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    kind: SourceKind
    url: str = Field(min_length=1, max_length=2000)
    tier: Tier
    enabled: bool = True
    poll_minutes: int = Field(ge=POLL_MIN, le=POLL_MAX)

    @model_validator(mode="after")
    def _url_fits_kind(self) -> SourceFields:
        p = urlsplit(self.url)
        if p.scheme not in ("http", "https") or not p.hostname:
            raise ValueError("url must be a web address starting with https://")
        if self.kind == SourceKind.wikipedia:
            if p.hostname != "wikimedia.org" or "/pageviews/top/" not in p.path or "{date}" not in p.path:
                raise ValueError(
                    "url for Wikipedia must be the Wikimedia top-pageviews address ending in {date}, e.g. "
                    "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/{date}"
                )
        if self.kind == SourceKind.youtube_chart:
            if p.hostname != "www.googleapis.com" or p.path != "/youtube/v3/videos":
                raise ValueError(
                    "url for the YouTube chart must be https://www.googleapis.com/youtube/v3/videos?…"
                )
            if "key" in dict(parse_qsl(p.query)):
                raise ValueError("url must not contain the API key; set YOUTUBE_API_KEY in the settings file")
        return self


class SourceCreate(SourceFields):
    pass


class SourceUpdate(BaseModel):
    """Only the fields being changed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=120)
    kind: SourceKind | None = None
    url: str | None = Field(default=None, min_length=1, max_length=2000)
    tier: Tier | None = None
    enabled: bool | None = None
    poll_minutes: int | None = Field(default=None, ge=POLL_MIN, le=POLL_MAX)


class SourceOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: SourceKind
    url: str
    tier: int
    enabled: bool
    poll_minutes: int
    last_attempt_at: datetime | None
    last_ok_at: datetime | None
    last_error: str | None
    last_new_items: int
    item_count: int
    status: Literal["ok", "error", "never", "off"]


class QueuedOut(BaseModel):
    queued: int  # jobs added now
    already_queued: int  # sources that already had a fetch waiting


class StoryItemOut(BaseModel):
    id: uuid.UUID
    title: str
    url: str
    source_id: uuid.UUID
    source_name: str
    source_tier: int
    published_at: datetime | None
    fetched_at: datetime
    metrics: dict[str, Any]


class StoryOut(BaseModel):
    id: uuid.UUID
    title: str
    origin: StoryOrigin
    status: StoryStatus
    first_seen_at: datetime
    last_seen_at: datetime
    source_count: int
    items: list[StoryItemOut]
