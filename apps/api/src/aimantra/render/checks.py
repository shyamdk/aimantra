"""Quality checks on a rendered video (docs/03 §9.4, docs/02 F9), with FFprobe and one FFmpeg pass.

Every check returns what was measured, what was expected and, when it fails, a reason a person can act
on. A failed check blocks approval (F10). A check that couldn't be run counts as failed, never passed."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from aimantra.audio import mixing

WIDTH, HEIGHT, FPS = 1080, 1920, 30
DURATION_TOLERANCE = 0.10
LUFS_RANGE = (-16.0, -12.0)
MAX_SILENCE_S = 1.5
SILENCE_NOISE_DB = -50
MAX_BLACK_S = 0.5
MAX_BYTES = 200 * 1024 * 1024


def _check(key: str, label: str, ok: bool, value: str, expected: str, reason: str | None) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "ok": ok,
        "value": value,
        "expected": expected,
        "reason": None if ok else reason,
    }


def _fps(rate: str) -> float:
    n, _, d = rate.partition("/")
    try:
        return float(n) / float(d or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0


def faststart(path: Path) -> bool:
    """True when the index (moov) comes before the media (mdat), so a browser can start playing at once."""
    with path.open("rb") as f:
        while True:
            head = f.read(8)
            if len(head) < 8:
                return False
            size = int.from_bytes(head[:4], "big")
            kind = head[4:8]
            if kind == b"moov":
                return True
            if kind == b"mdat":
                return False
            if size == 1:
                size = int.from_bytes(f.read(8), "big") - 8
            elif size < 8:
                return False
            f.seek(size - 8, 1)


def _spans(text: str, start: str, end: str) -> list[tuple[float, float]]:
    starts = [float(x) for x in re.findall(rf"{start}:\s*(-?[\d.]+)", text)]
    ends = [float(x) for x in re.findall(rf"{end}:\s*(-?[\d.]+)", text)]
    return list(zip(starts, ends + [float("inf")] * (len(starts) - len(ends)), strict=False))


def _when(spans: list[tuple[float, float]]) -> str:
    def t(s: float) -> str:
        return "the end" if s == float("inf") else f"{int(s // 60)}:{s % 60:04.1f}"

    shown = ", ".join(f"{t(a)} to {t(b)}" for a, b in spans[:3])
    return shown + (f" and {len(spans) - 3} more" if len(spans) > 3 else "")


def _inside(box: dict[str, float], safe: dict[str, float]) -> bool:
    return (
        box["x"] >= safe["x"]
        and box["y"] >= safe["y"]
        and box["x"] + box["w"] <= safe["x"] + safe["w"]
        and box["y"] + box["h"] <= safe["y"] + safe["h"]
    )


def run(path: Path, *, target_seconds: int, layout: dict[str, Any]) -> list[dict[str, Any]]:
    """All checks on the file at `path`. Raises mixing.MixError if FFmpeg can't read it at all."""
    info = mixing.ffprobe(path)
    streams = info.get("streams", [])
    video: dict[str, Any] = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(info.get("format", {}).get("duration") or 0)
    out: list[dict[str, Any]] = []

    w, h = int(video.get("width") or 0), int(video.get("height") or 0)
    out.append(
        _check(
            "resolution",
            "Size",
            (w, h) == (WIDTH, HEIGHT),
            f"{w} x {h}",
            f"{WIDTH} x {HEIGHT}",
            "The video isn't 1080 x 1920; render it again.",
        )
    )
    fps = _fps(str(video.get("avg_frame_rate") or video.get("r_frame_rate") or "0"))
    out.append(
        _check(
            "fps",
            "Frame rate",
            abs(fps - FPS) < 0.01,
            f"{fps:g} fps",
            f"{FPS} fps",
            "The frame rate is wrong; render it again.",
        )
    )
    low, high = target_seconds * (1 - DURATION_TOLERANCE), target_seconds * (1 + DURATION_TOLERANCE)
    long = duration > high
    out.append(
        _check(
            "duration",
            "Length",
            low <= duration <= high,
            f"{duration:.1f} s",
            f"{low:.0f} to {high:.0f} s (target {target_seconds} s)",
            (
                "Too long: shorten the script (the voice-over sets the length), then remake the voice-over."
                if long
                else "Too short: lengthen the script, then remake the voice-over."
            ),
        )
    )
    codec_ok = video.get("codec_name") == "h264" and str(video.get("profile", "")).startswith("High")
    out.append(
        _check(
            "codec",
            "Format",
            codec_ok and (audio is None or audio.get("codec_name") == "aac") and faststart(path),
            f"{video.get('codec_name', '?')} {video.get('profile', '')}, "
            f"{audio.get('codec_name', 'no audio') if audio else 'no audio'}"
            f"{', fast start' if faststart(path) else ''}",
            "H.264 High, AAC, fast start",
            "The file isn't in the expected format; render it again.",
        )
    )
    out.append(
        _check(
            "audio",
            "Sound",
            audio is not None,
            "present" if audio else "missing",
            "present",
            "The video has no sound: make the voice-over, then render again.",
        )
    )
    size = path.stat().st_size
    out.append(
        _check(
            "size",
            "File size",
            size < MAX_BYTES,
            f"{size / 1024 / 1024:.1f} MB",
            "under 200 MB",
            "The file is too big for the platforms; shorten the video.",
        )
    )

    # one decoding pass for black frames, silences and loudness
    af = f"silencedetect=noise={SILENCE_NOISE_DB}dB:d={MAX_SILENCE_S},ebur128" if audio else None
    args = ["-i", str(path), "-vf", f"blackdetect=d={MAX_BLACK_S}:pix_th=0.10"]
    args += ["-af", af] if af else ["-an"]
    text = mixing.ffmpeg(*args, "-f", "null", "-").stderr.decode(errors="replace")

    black = _spans(text, "black_start", "black_end")
    out.append(
        _check(
            "black",
            "Black frames",
            not black,
            _when(black) if black else "none",
            f"none longer than {MAX_BLACK_S} s",
            f"The picture goes black at {_when(black)}. Check that scene's picture or background.",
        )
    )
    if audio:
        silent = _spans(text, "silence_start", "silence_end")
        out.append(
            _check(
                "silence",
                "Silences",
                not silent,
                _when(silent) if silent else "none",
                f"none longer than {MAX_SILENCE_S} s",
                f"The sound stops at {_when(silent)}. Redo the voice for that scene, or add music.",
            )
        )
        summary = text[text.rfind("Summary:") :]
        m = re.search(r"I:\s+(-?[\d.]+|-inf)\s+LUFS", summary)
        lufs = float(m.group(1)) if m and m.group(1) != "-inf" else None
        ok = lufs is not None and LUFS_RANGE[0] <= lufs <= LUFS_RANGE[1]
        out.append(
            _check(
                "loudness",
                "Loudness",
                ok,
                f"{lufs:.1f} LUFS" if lufs is not None else "not measured",
                f"{LUFS_RANGE[0]:g} to {LUFS_RANGE[1]:g} LUFS",
                "The sound is too quiet or too loud; remake the voice-over.",
            )
        )

    safe = layout.get("safe")
    boxes = layout.get("boxes") or {}
    outside = [k for k, b in boxes.items() if safe and not _inside(b, safe)]
    out.append(
        _check(
            "safe_zone",
            "Captions and text",
            bool(safe and boxes) and not outside,
            "inside the safe area"
            if safe and boxes and not outside
            else (f"outside: {', '.join(outside)}" if outside else "not reported by the renderer"),
            "inside the area the apps don't cover",
            "Some text would sit under the apps' buttons; the renderer's layout needs fixing.",
        )
    )
    return out
