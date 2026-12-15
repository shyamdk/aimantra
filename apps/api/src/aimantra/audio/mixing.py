"""Joining, loudness and music (docs/03 §9.3) with FFmpeg and numpy.

- Scene clips (16-bit mono PCM, 24 kHz) are joined with a short gap between scenes.
- Loudness: two-pass `loudnorm` to the target (-14 LUFS, -1 dBTP), in linear mode so the voice isn't
  squashed; the result is measured again with `ebur128` and the numbers kept on the track.
- Music: the bed is looped or cut to length, set to a base level, and pulled down further while
  someone speaks. The volume curve comes from the word timings (D33), then the mix is normalised the
  same way. 48 kHz stereo out.

FFmpeg is a system tool: when it's missing every step says how to install it."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

OUT_RATE = 48_000
TIMEOUT_S = 300
FFMPEG_HINT = (
    "FFmpeg isn't installed. On a Mac run `brew install ffmpeg`; in studio it is part of the worker "
    "image (rebuild with `make images`)."
)


class MixError(Exception):
    """Audio processing failed; the message is for people."""


@dataclass(frozen=True)
class Loudness:
    lufs: float
    true_peak: float


def ffmpeg_problem() -> str | None:
    return None if shutil.which("ffmpeg") and shutil.which("ffprobe") else FFMPEG_HINT


def _run(args: list[str], *, stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    if ffmpeg_problem():
        raise MixError(FFMPEG_HINT)
    try:
        return subprocess.run(  # noqa: S603 - fixed program, arguments built here
            args, input=stdin, capture_output=True, check=True, timeout=TIMEOUT_S
        )
    except subprocess.CalledProcessError as e:
        tail = e.stderr.decode(errors="replace").strip().splitlines()[-1:] or ["no details"]
        raise MixError(f"FFmpeg failed: {tail[0][:200]}") from None
    except subprocess.TimeoutExpired:
        raise MixError("FFmpeg took too long.") from None


def ffmpeg(*args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    return _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", *args], stdin=stdin)


def ffprobe(path: Path) -> dict[str, Any]:
    r = _run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    return json.loads(r.stdout or b"{}")  # type: ignore[no-any-return]


# --- PCM helpers ---------------------------------------------------------------------------------


def write_wav(path: Path, pcm: bytes, rate: int, channels: int = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(channels)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(pcm)


def wav_bytes(pcm: bytes, rate: int, channels: int = 1) -> bytes:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "a.wav"
        write_wav(p, pcm, rate, channels)
        return p.read_bytes()


def read_wav_pcm(data: bytes) -> tuple[bytes, int]:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "a.wav"
        p.write_bytes(data)
        with wave.open(str(p), "rb") as f:
            return f.readframes(f.getnframes()), f.getframerate()


def join(clips: list[bytes], rate: int, gap_ms: int) -> tuple[bytes, list[int]]:
    """Concatenate 16-bit mono clips with `gap_ms` of silence between them. Returns the audio and the
    start of each clip in ms."""
    gap = b"\x00\x00" * (rate * gap_ms // 1000)
    out = bytearray()
    starts = []
    for i, c in enumerate(clips):
        if i:
            out += gap
        starts.append(len(out) // 2 * 1000 // rate)
        out += c
    return bytes(out), starts


# --- loudness ------------------------------------------------------------------------------------


def _last_json(stderr: bytes) -> dict[str, str]:
    text = stderr.decode(errors="replace")
    start = text.rfind("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise MixError("FFmpeg's loudness analysis returned nothing.")
    return json.loads(text[start : end + 1])  # type: ignore[no-any-return]


def measure(path: Path) -> Loudness:
    r = ffmpeg("-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-")
    text = r.stderr.decode(errors="replace")
    summary = text[text.rfind("Summary:") :]
    i = re.search(r"I:\s+(-?[\d.]+|-inf)\s+LUFS", summary)
    tp = re.search(r"Peak:\s+(-?[\d.]+|-inf)\s+dBFS", summary)
    if not i or not tp:
        raise MixError("Couldn't measure the loudness.")

    def num(s: str) -> float:
        return -70.0 if s == "-inf" else float(s)

    return Loudness(num(i.group(1)), num(tp.group(1)))


def normalise(inputs: list[str], dst: Path, *, lufs: float, true_peak: float, channels: int) -> Loudness:
    """Two-pass loudnorm of the input (FFmpeg input arguments) into a 16-bit WAV at OUT_RATE."""
    base = f"loudnorm=I={lufs}:TP={true_peak}:LRA=20"
    first = ffmpeg(*inputs, "-af", f"{base}:print_format=json", "-f", "null", "-")
    m = _last_json(first.stderr)
    if m.get("input_i") in (None, "-inf"):
        raise MixError("The audio is silent.")
    second = (
        f"{base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
        f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true"
    )
    dst.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg(*inputs, "-af", second, "-ar", str(OUT_RATE), "-ac", str(channels), "-c:a", "pcm_s16le", str(dst))
    return measure(dst)


# --- music ---------------------------------------------------------------------------------------


def speech_segments(words: list[dict[str, Any]], *, merge_gap_ms: int = 350) -> list[tuple[int, int]]:
    """Stretches where someone is speaking (ms), from the word timings: words closer than
    `merge_gap_ms` are one stretch."""
    spans = sorted((int(w["s"]), int(w["e"])) for w in words if int(w["e"]) > int(w["s"]))
    out: list[list[int]] = []
    for s, e in spans:
        if out and s - out[-1][1] <= merge_gap_ms:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [(s, e) for s, e in out]


def duck_curve(
    total_ms: int,
    segments: list[tuple[int, int]],
    *,
    base_db: float,
    duck_db: float,
    attack_ms: int = 120,
    release_ms: int = 350,
    fade_ms: int = 1000,
) -> np.ndarray:
    """Music gain per millisecond (linear): `base_db`, `duck_db` lower while speaking with smooth ramps
    (down in `attack_ms` before a word, back up over `release_ms` after it), and a fade at the end."""
    speaking = np.zeros(total_ms, dtype=np.float64)
    for s, e in segments:
        speaking[max(0, s - attack_ms) : min(total_ms, e + release_ms)] = 1.0
    # ramps: a moving average over the attack length smooths the edges of the mask
    k = max(1, attack_ms)
    smooth = np.convolve(speaking, np.ones(k) / k, mode="same")
    gain_db = base_db - duck_db * np.clip(smooth, 0.0, 1.0)
    gain = np.power(10.0, gain_db / 20.0)
    fade = min(fade_ms, total_ms)
    if fade:
        gain[total_ms - fade :] *= np.linspace(1.0, 0.0, fade)
    return gain


def decode(path: Path, *, channels: int, max_ms: int | None = None) -> np.ndarray:
    """Any audio file as float32 samples, shape (n, channels), at OUT_RATE."""
    args = ["-i", str(path)]
    if max_ms is not None:
        args += ["-t", f"{max_ms / 1000:.3f}"]
    r = ffmpeg(*args, "-vn", "-f", "f32le", "-ac", str(channels), "-ar", str(OUT_RATE), "-")
    return np.frombuffer(r.stdout, dtype=np.float32).reshape(-1, channels)


def mix(
    voice: Path,
    music: Path,
    dst: Path,
    *,
    words: list[dict[str, Any]],
    voice_ms: int,
    tail_ms: int,
    base_db: float,
    duck_db: float,
    lufs: float,
    true_peak: float,
) -> Loudness:
    """Voice over a ducked music bed, normalised. The music loops if it's shorter than the voice."""
    total_ms = voice_ms + tail_ms
    n = total_ms * OUT_RATE // 1000
    v = decode(voice, channels=2)
    m = decode(music, channels=2, max_ms=total_ms)
    if len(m) == 0:
        raise MixError("The music file has no audio.")
    if len(m) < n:
        m = np.tile(m, (n // len(m) + 1, 1))
    m = m[:n]
    v = np.pad(v[:n], ((0, max(0, n - len(v))), (0, 0)))
    gain_ms = duck_curve(total_ms, speech_segments(words), base_db=base_db, duck_db=duck_db)
    gain = np.repeat(gain_ms, OUT_RATE // 1000)[:n]
    if len(gain) < n:
        gain = np.pad(gain, (0, n - len(gain)), mode="edge")
    out = v + m * gain[:, None].astype(np.float32)
    with tempfile.TemporaryDirectory() as d:
        raw = Path(d) / "mix.f32"
        raw.write_bytes(out.astype("<f4").tobytes())
        return normalise(
            ["-f", "f32le", "-ar", str(OUT_RATE), "-ac", "2", "-i", str(raw)],
            dst,
            lufs=lufs,
            true_peak=true_peak,
            channels=2,
        )
