"""What the system can make: the choices a channel profile picks from.

These describe the renderer's and the audio pipeline's capabilities, not any channel's rules. A channel's
own rules (pillars, tone, banned topics, colours…) live only in its profile, never in code."""

from __future__ import annotations

import enum


class VisualStyle(enum.StrEnum):
    stick_figure = "stick_figure"
    photo_story = "photo_story"
    illustrated = "illustrated"
    kinetic_text = "kinetic_text"


class CaptionStyle(enum.StrEnum):
    word_highlight = "word_highlight"  # the current word lights up (docs/03 §9.2)
    bold_pop = "bold_pop"  # one or two words at a time, large, popping in
    minimal = "minimal"  # a plain line of text near the bottom


class MusicMood(enum.StrEnum):
    curious = "curious"
    upbeat = "upbeat"
    calm = "calm"
    dramatic = "dramatic"
    playful = "playful"
    none = "none"


class Font(enum.StrEnum):
    """Open-licence fonts (SIL OFL) the renderer will bundle in F9."""

    inter = "Inter"
    poppins = "Poppins"
    montserrat = "Montserrat"
    bebas_neue = "Bebas Neue"
    nunito = "Nunito"
    roboto_slab = "Roboto Slab"
    baloo_2 = "Baloo 2"


class ChannelStatus(enum.StrEnum):
    draft = "draft"  # still being set up; later features warn before using it
    active = "active"


LABELS: dict[str, dict[str, str]] = {
    "visual_style": {
        "stick_figure": "Stick figure",
        "photo_story": "Photo story (your images)",
        "illustrated": "Illustrated (generated images)",
        "kinetic_text": "Kinetic text",
    },
    "caption_style": {"word_highlight": "Word highlight", "bold_pop": "Bold pop", "minimal": "Minimal"},
    "music_mood": {m.value: m.value.capitalize() for m in MusicMood} | {"none": "No music"},
    "font": {f.value: f.value for f in Font},
    "status": {"draft": "Draft", "active": "Active"},
}
