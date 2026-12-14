"""Checking and cleaning an uploaded image (docs/03 §14): the type comes from the content, never the
file name; size and dimensions are limited; the picture is re-encoded, which drops EXIF (GPS, camera,
owner), comments and other metadata, after turning it upright and into sRGB."""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

from aimantra.core.errors import AppError

MAX_BYTES = 20 * 1024 * 1024
MIN_SHORT_SIDE = 720  # a 9:16 frame is 1080 wide; smaller photos look soft even before cropping
MAX_SIDE = 12_000
MAX_PIXELS = 60_000_000  # also Pillow's decompression-bomb limit for anything we open
ACCEPTED = {"JPEG", "PNG", "WEBP"}
THUMB = 512

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


@dataclass(frozen=True)
class Cleaned:
    data: bytes
    mime: str
    ext: str
    width: int
    height: int
    sha256: str
    thumb: bytes


def _srgb(img: Image.Image) -> Image.Image:
    icc = img.info.get("icc_profile")
    if not icc:
        return img
    try:
        src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        return ImageCms.profileToProfile(img, src, ImageCms.createProfile("sRGB"), outputMode=img.mode) or img
    except (ImageCms.PyCMSError, OSError, ValueError):
        return img  # a broken profile: keep the pixels as they are


def clean(raw: bytes) -> Cleaned:
    if len(raw) > MAX_BYTES:
        raise AppError(413, "too_large", f"Images can be at most {MAX_BYTES // (1024 * 1024)} MB.")
    try:
        img: Image.Image = Image.open(io.BytesIO(raw))
        fmt = img.format
        if fmt not in ACCEPTED:
            raise AppError(415, "unsupported_type", "Upload a JPEG, PNG or WebP image (export HEIC as JPEG).")
        w, h = img.size
        if max(w, h) > MAX_SIDE or w * h > MAX_PIXELS:
            raise AppError(422, "too_big", f"The image is {w} x {h}; at most {MAX_SIDE} pixels a side.")
        img.load()
    except AppError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        raise AppError(415, "unsupported_type", "That file isn't an image we can read.") from None
    img = ImageOps.exif_transpose(img) or img
    w, h = img.size
    if min(w, h) < MIN_SHORT_SIDE:
        raise AppError(
            422,
            "too_small",
            f"The image is {w} x {h}; the shorter side needs at least {MIN_SHORT_SIDE} pixels.",
        )
    img = _srgb(img)
    alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
    out = io.BytesIO()
    if alpha:
        img = img.convert("RGBA")
        img.save(out, "PNG", optimize=True)  # no exif, icc or text chunks are written
        mime, ext = "image/png", "png"
    else:
        img = img.convert("RGB")
        img.save(out, "JPEG", quality=92, optimize=True)
        mime, ext = "image/jpeg", "jpg"
    data = out.getvalue()
    thumb_img = img.convert("RGB")
    thumb_img.thumbnail((THUMB, THUMB))
    t = io.BytesIO()
    thumb_img.save(t, "JPEG", quality=80)
    return Cleaned(data, mime, ext, img.width, img.height, hashlib.sha256(data).hexdigest(), t.getvalue())


SCREEN_SIDE = 1568  # the longest side Claude looks at without downscaling; about 1,600 input tokens


def for_screen(data: bytes) -> bytes:
    """A JPEG of the stored image at the size the vision model reads."""
    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.thumbnail((SCREEN_SIDE, SCREEN_SIDE))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()
