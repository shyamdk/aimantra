"""The channel profile's shape and rules. Used for the API, the seed file and every reader."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from aimantra.channels.options import CaptionStyle, ChannelStatus, Font, MusicMood, VisualStyle

Text = Annotated[str, StringConstraints(strip_whitespace=True)]
HexColour = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^#[0-9a-fA-F]{6}$"),
]


def _clean_list(items: list[str], *, label: str, max_len: int) -> list[str]:
    """Trim, drop blanks, refuse duplicates (ignoring case) and over-long entries."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in items:
        item = raw.strip()
        if not item:
            continue
        if len(item) > max_len:
            raise ValueError(f"each {label} must be at most {max_len} characters ({item[:20]}…)")
        if item.lower() in seen:
            raise ValueError(f"{label} {item!r} is listed twice")
        seen.add(item.lower())
        out.append(item)
    return out


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Colours(Strict):
    primary: HexColour
    accent: HexColour
    background: HexColour
    text: HexColour


class Fonts(Strict):
    heading: Font
    body: Font


class StyleDefaults(Strict):
    visual_style: VisualStyle
    caption_style: CaptionStyle
    colours: Colours
    fonts: Fonts
    music_mood: MusicMood
    illustrated_style_prompt: Annotated[Text, Field(max_length=1000)] = ""
    watermark: Annotated[Text, Field(max_length=40)] = ""


class Pronunciation(Strict):
    word: Annotated[Text, Field(min_length=1, max_length=80)]
    say: Annotated[Text, Field(min_length=1, max_length=120)]


class ChannelProfile(Strict):
    """Everything the team edits on Settings → Channel."""

    name: Annotated[Text, Field(min_length=1, max_length=80)]
    niche: Annotated[Text, Field(min_length=1, max_length=200)]
    audience: Annotated[Text, Field(min_length=1, max_length=500)]
    tone: Annotated[Text, Field(min_length=1, max_length=500)]
    pillars: list[str] = Field(max_length=12)
    banned_topics: list[str] = Field(default_factory=list, max_length=50)
    style_defaults: StyleDefaults
    voice_id: Annotated[Text, Field(max_length=200)] = ""
    pronunciations: list[Pronunciation] = Field(default_factory=list, max_length=200)
    target_seconds: int = Field(ge=15, le=180)
    language: Literal["en"] = "en"  # Phase 1 is English only (docs/02 §Not in Phase 1)

    @field_validator("pillars")
    @classmethod
    def _pillars(cls, v: list[str]) -> list[str]:
        v = _clean_list(v, label="pillar", max_len=80)
        if not v:
            raise ValueError("add at least one content pillar")
        return v

    @field_validator("banned_topics")
    @classmethod
    def _banned(cls, v: list[str]) -> list[str]:
        return _clean_list(v, label="banned topic", max_len=120)

    @field_validator("voice_id")
    @classmethod
    def _voice(cls, v: str) -> str:
        v = v.strip()
        if v and not re.fullmatch(r"(kokoro|elevenlabs):[A-Za-z0-9_-]{2,64}", v):
            raise ValueError("pick a voice from the list (form: kokoro:af_heart)")
        return v

    @field_validator("pronunciations")
    @classmethod
    def _unique_words(cls, v: list[Pronunciation]) -> list[Pronunciation]:
        seen: set[str] = set()
        for p in v:
            if p.word.lower() in seen:
                raise ValueError(f"{p.word!r} has two pronunciations")
            seen.add(p.word.lower())
        return v


class ChannelUpdate(ChannelProfile):
    status: ChannelStatus
    version: int = Field(ge=1, description="the version this edit started from")


class ChannelOut(ChannelProfile):
    id: uuid.UUID
    status: ChannelStatus
    version: int
    updated_at: datetime
