"""Checking and cleaning an uploaded music file (F8). Like images (docs/03 §14): the type comes from the
content (FFprobe), never the file name; size and length are limited; the audio is re-encoded to AAC,
which drops tags, cover art and any other metadata. The same file always gives the same bytes, so a
duplicate is recognised."""

from __future__ import annotations

import hashlib
import tempfile
from dataclasses import dataclass
from pathlib import Path

from aimantra.audio import mixing
from aimantra.core.errors import AppError

MAX_BYTES = 40 * 1024 * 1024
MIN_MS = 5_000
MAX_MS = 20 * 60_000
ACCEPTED_FORMATS = {"mp3", "wav", "flac", "ogg", "mov,mp4,m4a,3gp,3g2,mj2", "aiff"}
ACCEPTED_CODECS = {
    "mp3", "aac", "alac", "flac", "vorbis", "opus",
    "pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_f32le", "pcm_s16be", "pcm_s24be",
}  # fmt: skip
NOT_MUSIC = "Upload music as MP3, WAV, M4A, FLAC or OGG."

# magic numbers of the image types the library takes; anything else is tried as audio
_IMAGE_MAGIC = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")


@dataclass(frozen=True)
class CleanedAudio:
    data: bytes
    mime: str
    ext: str
    duration_ms: int
    sha256: str


def looks_like_image(raw: bytes) -> bool:
    return raw.startswith(_IMAGE_MAGIC) or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")


def clean(raw: bytes) -> CleanedAudio:
    if len(raw) > MAX_BYTES:
        raise AppError(413, "too_large", f"Music files can be at most {MAX_BYTES // (1024 * 1024)} MB.")
    if (problem := mixing.ffmpeg_problem()) is not None:
        raise AppError(503, "setup", problem)
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "upload"
        src.write_bytes(raw)
        try:
            info = mixing.ffprobe(src)
        except mixing.MixError:
            raise AppError(
                415, "unsupported_type", f"That file isn't audio we can read. {NOT_MUSIC}"
            ) from None
        fmt = str(info.get("format", {}).get("format_name", ""))
        audio = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
        video = [
            s
            for s in info.get("streams", [])
            if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")
        ]
        if fmt not in ACCEPTED_FORMATS or not audio or video:
            raise AppError(415, "unsupported_type", NOT_MUSIC)
        if audio[0].get("codec_name") not in ACCEPTED_CODECS:
            raise AppError(415, "unsupported_type", NOT_MUSIC)
        try:
            ms = round(float(info["format"]["duration"]) * 1000)
        except (KeyError, TypeError, ValueError):
            raise AppError(415, "unsupported_type", "Couldn't tell how long that music is.") from None
        if ms < MIN_MS:
            raise AppError(422, "too_short", "The music is shorter than 5 seconds.")
        if ms > MAX_MS:
            raise AppError(422, "too_long", "The music is longer than 20 minutes.")
        out = Path(d) / "clean.m4a"
        try:
            mixing.ffmpeg(
                "-i", str(src), "-map", "0:a:0", "-vn", "-map_metadata", "-1", "-map_chapters", "-1",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                "-fflags", "+bitexact", "-flags:a", "+bitexact", "-movflags", "+faststart",
                str(out),
            )  # fmt: skip
        except mixing.MixError as e:
            raise AppError(415, "unsupported_type", f"The music couldn't be converted ({e}).") from None
        data = out.read_bytes()
    return CleanedAudio(
        data=data, mime="audio/mp4", ext="m4a", duration_ms=ms, sha256=hashlib.sha256(data).hexdigest()
    )
