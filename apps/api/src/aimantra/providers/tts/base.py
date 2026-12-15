"""The voice (text-to-speech) provider interface (docs/03 §6, F8). Domain code calls
`tts.speak(...)` and never a vendor SDK.

Every provider returns 16-bit mono PCM at SAMPLE_RATE plus a start and end time for every word of the
text it was given (split on whitespace), so captions can follow the words. Providers that can't time
words aren't accepted."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

SAMPLE_RATE = 24_000  # every clip is 16-bit mono PCM at this rate


class TTSError(Exception):
    """The voice couldn't be made. The job records the message; nothing is published without audio."""


class TTSSetupError(TTSError):
    """Something the voice needs isn't installed (a model file, FFmpeg, a key). The message says how to
    fix it, in words a teammate can follow."""


@dataclass(frozen=True)
class WordTime:
    word: str
    start_ms: int
    end_ms: int


@dataclass
class Speech:
    pcm: bytes  # 16-bit little-endian mono at SAMPLE_RATE
    words: list[WordTime]
    provider: str
    voice: str
    model: str
    characters: int  # what the provider bills on
    usd: Decimal = Decimal(0)
    notes: list[str] = field(default_factory=list)

    @property
    def duration_ms(self) -> int:
        return len(self.pcm) // 2 * 1000 // SAMPLE_RATE


@dataclass(frozen=True)
class VoiceInfo:
    id: str  # "<provider>:<voice>", as stored on the channel
    name: str
    accent: str  # "American", "British", …
    gender: str
    paid: bool


class TTSProvider(Protocol):
    name: str

    def available(self) -> str | None:
        """None when ready, else what to do to set it up."""
        ...

    def voices(self) -> list[VoiceInfo]: ...

    def synthesize(self, text: str, voice: str) -> Speech: ...


def parse_voice_id(voice_id: str) -> tuple[str, str]:
    """'kokoro:af_heart' -> ('kokoro', 'af_heart')."""
    provider, sep, voice = voice_id.partition(":")
    if not sep or not provider or not voice:
        raise TTSError(f"The channel's voice {voice_id!r} isn't in the form provider:voice.")
    return provider, voice
