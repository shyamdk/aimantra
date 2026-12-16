"""What a video is rendered from (props.json; the renderer's VideoProps in apps/renderer/src/video/types.ts)
and its inputs hash (docs/03 §9.4): props + the checksums of every media file + renderer version, build
and settings. The same hash gives the same video, byte for byte (renderer test), so it can be reused."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from aimantra.assets.models import Asset, Origin, SceneAsset
from aimantra.audio.models import AudioTrack
from aimantra.channels.models import Channel
from aimantra.core.storage import storage
from aimantra.editorial.models import ContentVersion
from aimantra.render.client import Info

END_TAIL_MS = 1300  # video ends this long after the last word (end card; under the 1.5 s silence check)
END_CARD_SUBTITLE = "Follow for more"
CREDITED = (Origin.licensed, Origin.public_domain)


@dataclass(frozen=True)
class Inputs:
    props: dict[str, Any]
    media: dict[str, str]  # storage key → sha256

    def hash(self, info: Info) -> str:
        return inputs_hash(self.props, self.media, info)


def inputs_hash(props: dict[str, Any], media: dict[str, str], info: Info) -> str:
    doc = {
        "props": props,
        "media": media,
        "renderer": {"version": info.version, "build": info.build},
        "settings": info.settings,
    }
    canonical = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def file_sha256(key: str) -> str:
    h = hashlib.sha256()
    with storage().local_path(key).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def duration_ms(track: AudioTrack) -> int:
    """The video's length: until shortly after the last word. The voice-over's own tail (silence, or the
    music fading out) is cut there, so the end never goes quiet for longer than the silence check allows."""
    last = max((int(w["e"]) for w in track.word_timings), default=int(track.duration_ms or 0))
    return last + END_TAIL_MS


def theme(channel: Channel) -> dict[str, Any]:
    sd = channel.style_defaults
    c = sd.get("colours", {})
    fonts = sd.get("fonts", {})
    return {
        "primary": c.get("primary", "#ffcc00"),
        "accent": c.get("accent", "#ff4f79"),
        "background": c.get("background", "#101828"),
        "text": c.get("text", "#ffffff"),
        "heading": fonts.get("heading", "Inter"),
        "body": fonts.get("body", "Inter"),
        "caption_style": sd.get("caption_style", "word_highlight"),
        "watermark": sd.get("watermark", "") or "",
    }


def build(db: Session, *, version: ContentVersion, track: AudioTrack, channel: Channel) -> Inputs:
    """The props for this script version with this voice-over and the pictures chosen for its scenes."""
    sb = version.payload
    timing = {s["index"]: s for s in track.scenes}
    rows = {
        r.scene_index: r for r in db.scalars(select(SceneAsset).where(SceneAsset.version_id == version.id))
    }
    assets = {
        a.id: a for a in db.scalars(select(Asset).where(Asset.id.in_([r.asset_id for r in rows.values()])))
    }
    media: dict[str, str] = {}
    scenes = []
    last_end = 0
    for s in sb["scenes"]:
        t = timing.get(s["index"], {})
        start = int(t.get("start_ms", last_end))
        end = int(t.get("end_ms", start))
        last_end = end
        v = s["visual"]
        picture = None
        r = rows.get(s["index"])
        if r is not None and v["kind"] in ("photo", "illustration"):
            a = assets[r.asset_id]
            media[a.path] = a.sha256
            picture = {
                "src": a.path,
                "crop": {k: float(r.crop[k]) for k in ("x", "y", "zoom")},
                "credit": a.credit if a.origin in CREDITED else "",
            }
        scenes.append(
            {
                "index": s["index"],
                "kind": v["kind"],
                "start_ms": start,
                "end_ms": end,
                "narration": s["narration"],
                "on_screen_text": s.get("on_screen_text"),
                "characters": v.get("characters", []),
                "props": v.get("props", []),
                "background": v.get("background"),
                "motion": v.get("motion", "none"),
                "emphasis": v.get("emphasis", []),
                "picture": picture,
            }
        )
    audio = track.mix_path or track.path
    if audio:
        media[audio] = file_sha256(audio)
    props = {
        "title": sb["title"],
        "hook": sb.get("hook", ""),
        "duration_ms": duration_ms(track),
        "theme": theme(channel),
        "audio": audio,
        "words": track.word_timings,
        "scenes": scenes,
        "end_card": {"title": channel.name, "subtitle": END_CARD_SUBTITLE},
    }
    return Inputs(props=props, media=media)
