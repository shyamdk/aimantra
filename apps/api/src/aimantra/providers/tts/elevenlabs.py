"""ElevenLabs, the cloud voice (F8). Off until ELEVENLABS_API_KEY is set; it is billed per character, so
the monthly cap is checked before each call and every call writes a cost entry (in `tts.speak`).

The "with-timestamps" endpoint returns the audio and when each character was spoken; words are put
together from the characters. Raw 24 kHz PCM is requested so clips from either provider join as-is."""

from __future__ import annotations

import base64
from decimal import Decimal
from typing import Any

import httpx

from aimantra.providers.tts.base import SAMPLE_RATE, Speech, TTSError, TTSSetupError, VoiceInfo, WordTime

API = "https://api.elevenlabs.io"
TIMEOUT = httpx.Timeout(120.0, connect=10.0)


class ElevenLabsProvider:
    name = "elevenlabs"

    def __init__(
        self, api_key: str, *, model: str, usd_per_1k_chars: float, client: httpx.Client | None = None
    ):
        self._key = api_key
        self.model = model
        self.usd_per_1k = Decimal(str(usd_per_1k_chars))
        self._client = client

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(base_url=API, timeout=TIMEOUT)
        return self._client

    def available(self) -> str | None:
        if not self._key:
            return "ElevenLabs isn't set up: add ELEVENLABS_API_KEY to the .env file and restart."
        return None

    def voices(self) -> list[VoiceInfo]:
        if self.available() is not None:
            return []
        try:
            r = self._http().get("/v2/voices", params={"page_size": 100}, headers={"xi-api-key": self._key})
            r.raise_for_status()
        except httpx.HTTPError:
            return []
        out = []
        for v in r.json().get("voices", []):
            if v.get("category") != "premade":  # library voices need a paid plan through the API
                continue
            labels = v.get("labels") or {}
            out.append(
                VoiceInfo(
                    id=f"elevenlabs:{v['voice_id']}",
                    name=str(v.get("name", "")).split(" - ")[0],
                    accent=str(labels.get("accent", "")).title(),
                    gender=str(labels.get("gender", "")),
                    paid=True,
                )
            )
        return out

    def synthesize(self, text: str, voice: str) -> Speech:
        if (problem := self.available()) is not None:
            raise TTSSetupError(problem)
        try:
            r = self._http().post(
                f"/v1/text-to-speech/{voice}/with-timestamps",
                params={"output_format": f"pcm_{SAMPLE_RATE}"},
                headers={"xi-api-key": self._key},
                json={"text": text, "model_id": self.model},
            )
        except httpx.HTTPError as e:
            raise TTSError(f"ElevenLabs couldn't be reached ({type(e).__name__}).") from None
        if r.status_code == 401:
            raise TTSSetupError("ElevenLabs refused the key: check ELEVENLABS_API_KEY and its permissions.")
        if r.status_code == 402:
            raise TTSError("ElevenLabs needs a paid plan for this voice or this many characters.")
        if r.status_code >= 400:
            raise TTSError(f"ElevenLabs said {r.status_code}: {_detail(r)}")
        body = r.json()
        pcm = base64.b64decode(body.get("audio_base64") or "")
        if not pcm:
            raise TTSError("ElevenLabs returned no audio.")
        words = words_from_characters(text, body.get("alignment") or {})
        chars = len(text)
        return Speech(
            pcm=pcm,
            words=words,
            provider=self.name,
            voice=voice,
            model=self.model,
            characters=chars,
            usd=(self.usd_per_1k * chars / 1000).quantize(Decimal("0.000001")),
        )


def _detail(r: httpx.Response) -> str:
    try:
        d = r.json().get("detail")
    except ValueError:
        return r.text[:200]
    return str(d.get("message") if isinstance(d, dict) else d)[:200]


def words_from_characters(text: str, alignment: dict[str, Any]) -> list[WordTime]:
    """Words from ElevenLabs's per-character times; the words are the text's own (split on spaces)."""
    chars = alignment.get("characters") or []
    starts = alignment.get("character_start_times_seconds") or []
    ends = alignment.get("character_end_times_seconds") or []
    spans: list[tuple[float, float]] = []
    open_start: float | None = None
    last_end = 0.0
    for c, s, e in zip(chars, starts, ends, strict=False):
        if str(c).isspace():
            if open_start is not None:
                spans.append((open_start, last_end))
                open_start = None
            continue
        if open_start is None:
            open_start = float(s)
        last_end = float(e)
    if open_start is not None:
        spans.append((open_start, last_end))
    expected = text.split()
    if len(spans) != len(expected):
        raise TTSError("ElevenLabs's word timings didn't line up with the text.")
    return [WordTime(w, round(a * 1000), round(b * 1000)) for w, (a, b) in zip(expected, spans, strict=True)]
