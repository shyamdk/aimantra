"""Guide mode for `make guide`: the real API and worker on a throwaway database, with free fake AI.

The user guide's screenshots (docs/user-guide.md) are taken by clicking through the real web app. This
module runs the app the way `make dev` does, except that:

- it uses its own database (aimantra_guide, dropped and made again by `reset`) and media folder, so it
  never touches dev or studio data;
- every AI provider is a fake from this folder, with demo answers about one made-up video, so it costs
  ₹0 and reaches no outside service; the trend feeds and article pages come from a fake internet;
- three demo people exist (an Owner, an Editor and a Reviewer), each with a one-time sign-in link.

It lives with the test fakes and is never part of a studio image. Commands:

    python tests/guide_server.py reset    # new database, demo team; prints the sign-in links as JSON
    python tests/guide_server.py api      # the API on GUIDE_API_PORT
    python tests/guide_server.py worker   # the background-job worker
"""

from __future__ import annotations

import io
import json
import math
import os
import re
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import psycopg
from PIL import Image, ImageDraw, ImageFilter
from psycopg import sql
from pydantic import BaseModel

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))

GUIDE_DB = "aimantra_guide"
DB_URL = os.environ.get("GUIDE_DATABASE_URL", f"postgresql://aimantra:aimantra@127.0.0.1:5433/{GUIDE_DB}")
PHOTO = ROOT / "var" / "guide" / "moon-photo.jpg"
WEB = os.environ.get("GUIDE_WEB_URL", "http://localhost:3300")

TEAM = (
    ("owner@guide.example", "Asha (Owner)", "owner"),
    ("editor@guide.example", "Ben (Editor)", "editor"),
    ("reviewer@guide.example", "Chitra (Reviewer)", "reviewer"),
)

os.environ.update(
    DATABASE_URL=DB_URL,
    ENV="dev",
    LOG_JSON="false",
    LOG_LEVEL="WARNING",
    MEDIA_ROOT=str(ROOT / "var" / "guide" / "media"),
    RENDERER_URL=os.environ.get("GUIDE_RENDERER_URL", "http://127.0.0.1:3301"),
    RENDER_CONCURRENCY=os.environ.get("RENDER_CONCURRENCY", "4"),
    PUBLIC_ORIGINS=WEB,
    GOOGLE_CLIENT_ID="guide.apps.googleusercontent.com",
    GOOGLE_CLIENT_SECRET="guide",
    ANTHROPIC_API_KEY="",
    ELEVENLABS_API_KEY="",
    YOUTUBE_API_KEY="",
    OLLAMA_URL="http://127.0.0.1:9",  # port 9 (discard): no local model either
    IMAGE_SERVER_URL="http://127.0.0.1:9",
)

# ---------------------------------------------------------------- the demo video's content

IDEA = "Why does the Moon look bigger near the horizon?"


def brief(system: str, user: str) -> BaseModel:
    from aimantra.topics.schemas import TopicBriefOut

    return TopicBriefOut(
        title=IDEA,
        angle=(
            "It's an illusion: the Moon is the same size, and your brain is fooled. "
            "Viewers can test it tonight."
        ),
        key_questions=[
            "Is the Moon really bigger near the horizon?",
            "What do photos and measurements show?",
            "Why does the brain see it as bigger?",
        ],
        fit=0.9,
        fit_reason="Everyday space science with a simple test viewers can try.",
    )


def research(system: str, user: str) -> BaseModel:
    from aimantra.research.schemas import AIClaim, AISource, ResearchOut

    def src(url: str, pub: str, quote: str) -> AISource:
        return AISource(url=url, publisher=pub, published_at="2026-11-20", quote=quote)

    nasa = src(
        "https://science.nasa.gov/moon/moon-illusion/",
        "NASA",
        "The Moon is not physically larger when it is near the horizon.",
    )
    esa = src(
        "https://www.esa.int/moon-illusion",
        "ESA",
        "Photographs show the rising Moon is the same width as when it is high in the sky.",
    )
    sci = src(
        "https://www.scientificamerican.com/moon-illusion/",
        "Scientific American",
        "Researchers still debate why the brain enlarges the horizon Moon.",
    )
    claims = [
        AIClaim(
            text="The Moon is the same size in photos whether it is low or high in the sky.",
            kind="fact",
            status="verified",
            notes="",
            sources=[nasa, esa],
        ),
        AIClaim(
            text="The Moon is about 384,000 km from Earth.",
            kind="number",
            status="verified",
            notes="",
            sources=[nasa, esa],
        ),
        AIClaim(
            text="Scientists still disagree on exactly why the brain enlarges the horizon Moon.",
            kind="fact",
            status="single_source",
            notes="Only one source says so directly.",
            sources=[sci],
        ),
    ]
    return ResearchOut(
        summary="The Moon looks bigger near the horizon, but it isn't: it's an illusion made by the brain.",
        claims=claims,
        open_questions=["Do people in every culture see the illusion?"],
    )


def _stick(narration: str, claims: list[str], poses: list[str], face: str, props: list[str], bg: str) -> Any:
    return {
        "style": "stick_figure",
        "narration": narration,
        "on_screen_text": None,
        "claim_ids": claims,
        "visual": {
            "kind": "stick_scene",
            "characters": [{"id": "a", "poses": poses, "expression": face}],
            "props": props,
            "background": bg,
            "asset_hint": "",
            "motion": "none",
            "emphasis": [],
        },
    }


def _photo(narration: str, claims: list[str], hint: str, motion: str, drawn: bool = False) -> Any:
    """A photo scene, or with `drawn` an illustrated one (its picture is made by "Make picture")."""
    return {
        "style": "illustrated" if drawn else "photo_story",
        "narration": narration,
        "on_screen_text": None,
        "claim_ids": claims,
        "visual": {
            "kind": "illustration" if drawn else "photo",
            "characters": [],
            "props": [],
            "background": None,
            "asset_hint": hint,
            "motion": motion,
            "emphasis": [],
        },
    }


def storyboard(system: str, user: str) -> BaseModel:
    """A 40-second script (about 76 words at 2 words a second) using the research's claims c1-c3."""
    from aimantra.editorial import storyboard as sb

    refs = re.findall(r"^(c\d+) ", re.sub(r".*<claims>\n?|</claims>.*", "", user, flags=re.DOTALL), re.M)
    c = [*refs, "", "", ""][:3]
    big = {
        "style": "kinetic_text",
        "narration": (
            "It is about three hundred and eighty four thousand kilometres away, and that never changes."
        ),
        "on_screen_text": "384,000 km",
        "claim_ids": [c[1]] if c[1] else [],
        "visual": {
            "kind": "big_number",
            "characters": [],
            "props": [],
            "background": None,
            "asset_hint": "",
            "motion": "none",
            "emphasis": ["384,000 km"],
        },
    }
    scenes = [
        _stick(
            "Ever noticed the Moon looks huge when it rises?",
            [],
            ["look_up", "point"],
            "surprised",
            ["moon"],
            "sky",
        ),
        _photo(
            "Photos show it is exactly the same size as when it is high in the sky.",
            [c[0]] if c[0] else [],
            "a full Moon rising over a city skyline",
            "slow_zoom_in",
        ),
        big,
        _stick(
            "So the trick happens in your brain, not in space.",
            [],
            ["think"],
            "confused",
            ["brain"],
            "classroom",
        ),
        _photo(
            "Near the horizon, trees and buildings make the Moon look big next to them.",
            [],
            "the Moon behind trees on a hill",
            "pan_left",
            drawn=True,
        ),
        _stick(
            "Scientists still argue about why. Try it tonight and see for yourself.",
            [c[2]] if c[2] else [],
            ["explain", "wave"],
            "excited",
            ["telescope"],
            "space",
        ),
    ]
    payload = {
        "title": "Why the Moon looks bigger near the horizon",
        "hook": "Ever noticed the Moon looks huge when it rises?",
        "target_seconds": 40,
        "style": "stick_figure",
        "scenes": [{"index": i, **s} for i, s in enumerate(scenes)],
        "platform_copy": {
            "youtube": {
                "title": "Why the Moon looks bigger near the horizon",
                "description": "It's an illusion. Sources: NASA, ESA.",
                "tags": ["moon", "illusion", "space"],
            },
            "instagram": {"caption": "The Moon illusion, explained.", "hashtags": ["#moon", "#science"]},
            "facebook": {"caption": "Why does the Moon look bigger near the horizon?"},
        },
        "disclosures": {"realistic_ai_imagery": False},
    }
    return sb.storyboard_model().model_validate(payload)


# ---------------------------------------------------------------- fake voice and pictures


class GuideVoice:
    """A free stand-in for the Kokoro voice: a soft tone per word at 2 words a second, so the video's
    length matches the script's estimate."""

    paid = False
    usd_per_char = Decimal(0)

    def __init__(self, name: str = "kokoro") -> None:
        self.name = name

    def available(self) -> str | None:
        return None

    def voices(self) -> list[Any]:
        from aimantra.providers.tts.base import VoiceInfo

        return [
            VoiceInfo(
                id=f"{self.name}:af_heart", name="Heart", accent="American", gender="female", paid=False
            ),
            VoiceInfo(
                id=f"{self.name}:bm_george", name="George", accent="British", gender="male", paid=False
            ),
        ]

    def synthesize(self, text: str, voice: str) -> Any:
        from aimantra.providers.tts.base import SAMPLE_RATE, Speech, WordTime

        sr, lead, word_ms, gap_ms = SAMPLE_RATE, 150, 380, 120
        words = text.split()
        audio = np.zeros((lead + len(words) * (word_ms + gap_ms)) * sr // 1000, dtype=np.float32)
        times, t = [], lead
        for i, w in enumerate(words):
            a, b = t * sr // 1000, (t + word_ms) * sr // 1000
            n = np.arange(b - a)
            env = np.sin(np.pi * n / (b - a))  # fade in and out: no clicks
            audio[a:b] = 0.25 * env * np.sin(2 * np.pi * (180 + 25 * (i % 5)) * n / sr)
            times.append(WordTime(w, t, t + word_ms))
            t += word_ms + gap_ms
        return Speech(
            pcm=(audio * 32767).astype("<i2").tobytes(),
            words=times,
            provider=self.name,
            voice=voice,
            model="guide",
            characters=len(text),
            usd=Decimal(0),
        )


def moon_picture(width: int, height: int, seed: int) -> bytes:
    """A simple night sky with a Moon and hills, drawn here (no model)."""
    img = Image.new("RGB", (width, height))
    px = ImageDraw.Draw(img)
    for y in range(height):
        k = y / height
        px.line([(0, y), (width, y)], fill=(int(10 + 40 * k), int(18 + 45 * k), int(48 + 70 * k)))
    r = min(width, height) // 5
    cx, cy = int(width * (0.3 + 0.4 * ((seed % 7) / 6))), int(height * 0.38)
    glow = Image.new("L", (width, height))
    ImageDraw.Draw(glow).ellipse([cx - 2 * r, cy - 2 * r, cx + 2 * r, cy + 2 * r], fill=90)
    img.paste((70, 80, 120), mask=glow.filter(ImageFilter.GaussianBlur(r // 2)))
    px.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(236, 232, 214))
    for i in range(5):
        a = (seed + i * 71) % 360
        d = r * (0.2 + 0.12 * i)
        x, y, s = cx + d * math.cos(math.radians(a)), cy + d * math.sin(math.radians(a)), r // (5 + i)
        px.ellipse([x - s, y - s, x + s, y + s], fill=(205, 201, 186))
    hill = [(0, height)] + [
        (x, int(height * (0.78 + 0.05 * math.sin(x / width * 6 + seed)))) for x in range(0, width + 20, 20)
    ]
    px.polygon([*hill, (width, height)], fill=(12, 20, 30))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return out.getvalue()


class GuidePictures:
    name = "local"
    model = "guide-picture"

    def problem(self) -> str | None:
        return None

    def generate(self, prompt: str, *, width: int, height: int, seed: int) -> Any:
        from aimantra.providers.image import Generated

        return Generated(
            data=moon_picture(width, height, seed),
            provider=self.name,
            model=self.model,
            licence="Drawn for the user guide",
            seconds=0.1,
        )


# ---------------------------------------------------------------- fake internet


def _rss(items: list[tuple[str, str]], title: str) -> bytes:
    from fake_web import rss

    return rss(items, title=title, when=datetime.now(UTC))


FEEDS = {
    "https://www.nasa.gov/news-release/feed/": (
        "NASA",
        [
            (
                "Artemis crew completes final Moon landing rehearsal",
                "https://www.nasa.gov/n/artemis-rehearsal",
            ),
            ("Webb telescope spots water vapour around a young star", "https://www.nasa.gov/n/webb-water"),
            ("NASA rover finds layered rocks in an old Mars lake", "https://www.nasa.gov/n/rover-lake"),
        ],
    ),
    "https://www.esa.int/rssfeed/Our_Activities/Space_Science": (
        "ESA",
        [
            ("Moon illusion: why the rising Moon looks so big", "https://www.esa.int/n/moon-illusion"),
            ("Solar Orbiter films a giant eruption on the Sun", "https://www.esa.int/n/solar-orbiter"),
        ],
    ),
    "https://www.science.org/rss/news_current.xml": (
        "Science",
        [("Robot hand learns to fold laundry by watching videos", "https://www.science.org/n/robot-hand")],
    ),
}


def _web(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if url.endswith("/robots.txt"):
        return httpx.Response(404)
    if request.method == "HEAD":
        return httpx.Response(200, headers={"content-type": "text/html"})
    if url in FEEDS:
        title, items = FEEDS[url]
        return httpx.Response(
            200, content=_rss(items, title), headers={"content-type": "application/rss+xml"}
        )
    if "feed" in url or "rss" in url or url.endswith(".xml") or "wikipedia" in url or "googleapis" in url:
        return httpx.Response(200, content=_rss([], "Feed"), headers={"content-type": "application/rss+xml"})
    words = "The Moon looks larger near the horizon, but cameras show it is the same size. " * 12
    body = (
        "<html><head><title>The Moon illusion</title><meta name='date' content='2026-11-20'></head><body>"
        f"<article><h1>The Moon illusion</h1><p>{words}</p><p>{words}</p></article></body></html>"
    )
    return httpx.Response(200, content=body.encode(), headers={"content-type": "text/html; charset=utf-8"})


def install_fakes() -> None:
    """Swap every provider and the internet for the guide's fakes. Must run in each process."""
    from aimantra.providers import image, llm, tts
    from aimantra.research import jobs as research_jobs
    from aimantra.research.schemas import ResearchOut
    from aimantra.trends import jobs as trend_jobs
    from aimantra.trends.fetch import SafeFetcher
    from fake_llm import FakeLLM

    claude = FakeLLM("claude")
    from aimantra.topics.schemas import TopicBriefOut

    claude.on(TopicBriefOut, brief)
    claude.on(ResearchOut, research)
    from aimantra.editorial import storyboard as sb

    claude.on(sb.storyboard_model(), storyboard)
    local = FakeLLM("ollama", responders={})
    local.responders.clear()
    llm.set_providers({"claude": claude, "ollama": local})
    tts.set_providers({"kokoro": GuideVoice("kokoro")})  # type: ignore[dict-item]
    image.set_provider(GuidePictures())  # type: ignore[arg-type]

    def fetcher(**kwargs: Any) -> SafeFetcher:
        return SafeFetcher(
            transport=httpx.MockTransport(_web),
            resolver=lambda host: ["93.184.216.34"],
            sleep=lambda s: None,
            **kwargs,
        )

    research_jobs.SafeFetcher = fetcher  # type: ignore[assignment,misc]
    trend_jobs.SafeFetcher = fetcher  # type: ignore[assignment,misc]


# ---------------------------------------------------------------- commands


def reset() -> dict[str, str]:
    """A new guide database with the demo team. Returns each person's one-time sign-in link."""
    admin = DB_URL.rsplit("/", 1)[0] + "/postgres"
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(GUIDE_DB)))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(GUIDE_DB)))
    from sqlalchemy import text

    from aimantra.core import migrate
    from aimantra.core.db import session_factory
    from aimantra.identity import service
    from aimantra.identity.models import Role, User, UserStatus

    migrate.upgrade()
    PHOTO.parent.mkdir(parents=True, exist_ok=True)
    PHOTO.write_bytes(moon_picture(1080, 1350, 3))  # the walkthrough attaches it as "your own photo"
    links = {}
    with session_factory()() as db:
        db.execute(text("UPDATE feature_flags SET enabled = true WHERE key = 'picture_generation'"))
        for email, name, role in TEAM:
            db.add(User(email=email, name=name, role=Role(role), status=UserStatus.active))
        db.flush()
        for email, _, role in TEAM:
            links[role] = f"{WEB}/api/auth/link/{service.create_login_link(db, email)}"
        db.commit()
    return links


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "reset":
        print(json.dumps(reset()))
        return 0
    install_fakes()
    if cmd == "api":
        import uvicorn

        from aimantra.main import create_app

        uvicorn.run(create_app(), host="127.0.0.1", port=int(os.environ.get("GUIDE_API_PORT", "8300")))
        return 0
    if cmd == "worker":
        from aimantra.worker import app

        app.run_worker()
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
