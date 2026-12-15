"""Kokoro, the free local voice (Apache-2.0), run with ONNX Runtime on the worker (D33).

We use the "timestamped" ONNX export, which returns how long each speech sound lasts alongside the
audio; adding those up gives each word's start and end exactly as the model spoke it, so no
speech-to-text pass is needed. espeak-ng (through kokoro-onnx's tokenizer) turns text into sounds.

The model files are fetched once by `make voice-models` into <media>/models/kokoro (MODEL_REVISION is
pinned and the model's checksum checked)."""

from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Any

from aimantra.providers.tts.base import SAMPLE_RATE, Speech, TTSError, TTSSetupError, VoiceInfo, WordTime

MODEL_REPO = "onnx-community/Kokoro-82M-v1.0-ONNX-timestamped"
MODEL_REVISION = "dd4401a9add81ac692d20e240d22ec9dda82cc29"
MODEL_FILE = "model.onnx"
MODEL_SHA256 = "651ea8291843a92276a4a003581a215cb07d15e47dde6fcfb1b768f9a1682054"
MAX_TOKENS = 500  # the model takes at most 510 sounds at once; longer text is split at sentences
ACCENTS = {"a": "American", "b": "British"}
GENDERS = {"f": "female", "m": "male"}
SETUP_HINT = "Run `make voice-models` once (it downloads about 330 MB of free Kokoro voice files)."

TRAILING = ".,!?;:\u2014\u2013\u2026\"')»” "
LEADING = "\"'(«“ \u2014\u2013"
_SENTENCE = re.compile(r"(?<=[.!?;:])\s+")
_CLAUSE = re.compile(r"(?<=[,\u2014\u2013])\s+")


class KokoroProvider:
    name = "kokoro"

    def __init__(self, folder: Path):
        self.folder = folder
        self._lock = threading.Lock()
        self._session: Any = None
        self._tokenizer: Any = None

    # --- setup ---------------------------------------------------------------------------------

    def available(self) -> str | None:
        if not (self.folder / MODEL_FILE).is_file():
            return f"The Kokoro voice model isn't installed in {self.folder}. {SETUP_HINT}"
        if not any((self.folder / "voices").glob("*.bin")):
            return f"No Kokoro voices are installed in {self.folder / 'voices'}. {SETUP_HINT}"
        return None

    def voices(self) -> list[VoiceInfo]:
        out = []
        for p in sorted((self.folder / "voices").glob("*.bin")):
            v = p.stem  # e.g. af_heart: a = American, f = female
            if len(v) < 4 or v[0] not in ACCENTS or v[1] not in GENDERS or v[2] != "_":
                continue
            out.append(
                VoiceInfo(
                    id=f"kokoro:{v}",
                    name=v[3:].replace("_", " ").title(),
                    accent=ACCENTS[v[0]],
                    gender=GENDERS[v[1]],
                    paid=False,
                )
            )
        return out

    def _load(self) -> tuple[Any, Any]:
        with self._lock:
            if self._session is None:
                if (problem := self.available()) is not None:
                    raise TTSSetupError(problem)
                try:
                    import onnxruntime as ort
                    from kokoro_onnx.tokenizer import Tokenizer
                except ImportError as e:  # pragma: no cover - the dependency is in pyproject
                    raise TTSSetupError(f"The Kokoro libraries aren't installed ({e}).") from None
                try:
                    tokenizer = Tokenizer()
                except RuntimeError as e:
                    raise TTSSetupError(f"espeak-ng, which Kokoro needs, couldn't be loaded ({e}).") from None
                opts = ort.SessionOptions()
                opts.log_severity_level = 3
                self._session = ort.InferenceSession(str(self.folder / MODEL_FILE), sess_options=opts)
                self._tokenizer = tokenizer
            return self._session, self._tokenizer

    def _style(self, voice: str) -> Any:
        import numpy as np

        if not re.fullmatch(r"[a-z]{2}_[a-z0-9_]+", voice):
            raise TTSError(f"{voice!r} isn't a Kokoro voice name.")
        path = self.folder / "voices" / f"{voice}.bin"
        if not path.is_file():
            raise TTSSetupError(f"The Kokoro voice {voice!r} isn't installed. {SETUP_HINT}")
        return np.fromfile(path, dtype=np.float32).reshape(-1, 1, 256)

    # --- speaking ------------------------------------------------------------------------------

    def synthesize(self, text: str, voice: str) -> Speech:
        import numpy as np

        session, tok = self._load()
        style = self._style(voice)
        pcm: list[Any] = []
        words: list[WordTime] = []
        offset = 0  # samples so far
        for chunk_words, ids, spans in self._chunks(tok, text):
            tokens = [0, *ids, 0]
            wav, dur = session.run(
                None,
                {
                    "input_ids": np.array([tokens], dtype=np.int64),
                    "style": style[min(len(ids), len(style) - 1)],
                    "speed": np.array([1.0], dtype=np.float32),
                },
            )
            wav, dur = np.asarray(wav[0], dtype=np.float32), np.asarray(dur[0], dtype=np.float64)
            words.extend(word_times(chunk_words, spans, dur, len(wav), offset))
            pcm.append(wav)
            offset += len(wav)
        audio = np.concatenate(pcm) if pcm else np.zeros(0, dtype=np.float32)
        data = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()
        return Speech(
            pcm=data,
            words=words,
            provider=self.name,
            voice=voice,
            model="kokoro-82m-v1.0",
            characters=len(text),
        )

    def _chunks(self, tok: Any, text: str) -> list[tuple[list[str], list[int], list[tuple[int, int]]]]:
        """Split the text into pieces the model can take, and turn each into sound tokens, remembering
        which tokens belong to which word."""
        out = []
        for piece in _pieces(text):
            words = piece.split()
            if not words:
                continue
            whole = tok.phonemize(piece)
            parts = whole.split(" ")
            if len(parts) != len(words):  # numbers and some punctuation phonemize to several parts
                parts = [tok.phonemize(w) for w in words]
            ids: list[int] = []
            spans: list[tuple[int, int]] = []
            for i, p in enumerate(parts):
                if i:
                    ids += tok.tokenize(" ", limit=None)
                start = len(ids) + 1  # +1: the padding token in front
                core = p.rstrip(TRAILING)  # a word ends at its last sound, not the pause after "."
                lead = len(p) - len(p.lstrip(LEADING))
                ids += tok.tokenize(p[:lead], limit=None)
                start = len(ids) + 1
                ids += tok.tokenize(core[lead:], limit=None)
                end = len(ids) + 1
                ids += tok.tokenize(p[len(core) :], limit=None)
                spans.append((start, end))
            if len(ids) > MAX_TOKENS:
                raise TTSError(
                    "A sentence is too long for the local voice to read in one go; split it into "
                    "shorter sentences."
                )
            out.append((words, ids, spans))
        return out


def _pieces(text: str) -> list[str]:
    """Sentences, and clauses of sentences that are long."""
    out: list[str] = []
    for sentence in _SENTENCE.split(text.strip()):
        if len(sentence) <= 220:
            out.append(sentence)
            continue
        buf = ""
        for clause in _CLAUSE.split(sentence):
            if buf and len(buf) + len(clause) > 220:
                out.append(buf)
                buf = clause
            else:
                buf = f"{buf} {clause}".strip()
        if buf:
            out.append(buf)
    return out


def word_times(
    words: list[str], spans: list[tuple[int, int]], durations: Any, n_samples: int, offset_samples: int
) -> list[WordTime]:
    """Each word's start and end from the per-token durations. Durations are in model frames; the audio
    is n_samples long, so one frame is n_samples / sum(durations) samples."""
    total = float(sum(durations))
    if total <= 0:
        raise TTSError("The local voice returned no timing information.")
    per = n_samples / total
    cum = [0.0]
    for d in durations:
        cum.append(cum[-1] + float(d))
    out = []
    for w, (a, b) in zip(words, spans, strict=True):
        start = offset_samples + cum[a] * per
        end = offset_samples + cum[max(a, b)] * per
        out.append(WordTime(w, round(start * 1000 / SAMPLE_RATE), round(end * 1000 / SAMPLE_RATE)))
    return out
