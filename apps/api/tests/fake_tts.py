"""A fake voice for tests: no model, no network. Each word is a short tone at a known time, so the
pipeline's word timings can be checked against where the sound really is."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

import numpy as np

from aimantra.providers.tts.base import SAMPLE_RATE, Speech, TTSError, VoiceInfo, WordTime

LEAD_MS = 120  # silence before the first word
WORD_MS = 180  # each word's tone
GAP_MS = 90  # silence after each word


@dataclass
class FakeTTS:
    name: str = "kokoro"
    paid: bool = False
    usd_per_char: Decimal = Decimal("0.0003")
    problem: str | None = None  # what available() reports
    fail_on: str | None = None  # text containing this raises TTSError
    calls: list[tuple[str, str]] = field(default_factory=list)

    def available(self) -> str | None:
        return self.problem

    def voices(self) -> list[VoiceInfo]:
        return [
            VoiceInfo(
                id=f"{self.name}:af_test", name="Test", accent="American", gender="female", paid=self.paid
            )
        ]

    def synthesize(self, text: str, voice: str) -> Speech:
        self.calls.append((text, voice))
        if self.fail_on and self.fail_on in text:
            raise TTSError("The fake voice failed.")
        words = text.split()
        sr = SAMPLE_RATE
        n = (LEAD_MS + len(words) * (WORD_MS + GAP_MS)) * sr // 1000
        audio = np.zeros(n, dtype=np.float32)
        times = []
        t = LEAD_MS
        for i, w in enumerate(words):
            a, b = t * sr // 1000, (t + WORD_MS) * sr // 1000
            freq = 300 + 40 * (i % 8)
            audio[a:b] = 0.3 * np.sin(2 * np.pi * freq * np.arange(b - a) / sr)
            times.append(WordTime(w, t, t + WORD_MS))
            t += WORD_MS + GAP_MS
        pcm = (audio * 32767).astype("<i2").tobytes()
        return Speech(
            pcm=pcm,
            words=times,
            provider=self.name,
            voice=voice,
            model="fake",
            characters=len(text),
            usd=(self.usd_per_char * len(text)) if self.paid else Decimal(0),
        )
