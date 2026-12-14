"""A fake LLM provider for tests: no network, deterministic answers, every call recorded.

Default answers behave like a sensible model so whole flows can run: the safety screen flags a banned
topic when one of its words appears in the text, stories about space or robots fit, and so on. A test
can replace the answer for a schema with `fake.on(Schema, fn)`, where fn(system, user) returns the
parsed model or raises (e.g. LLMError or Refused)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from aimantra.providers.llm.base import LLMError, LLMResult, T, Usage

Responder = Callable[[str, str], BaseModel]
USAGE = Usage(input_tokens=1000, output_tokens=200, cache_write_tokens=0, cache_read_tokens=0)


def _between(tag: str, text: str) -> str:
    m = re.search(rf"<{tag}>\n?(.*?)\n?</{tag}>", text, re.DOTALL)
    return m.group(1) if m else text


def _banned_topics(system: str) -> list[str]:
    m = re.search(r"(?:The channel's banned topics|Banned topics):\n((?:- .*\n?)+)", system)
    return [line[2:].strip() for line in m.group(1).splitlines()] if m else []


def _banned_match(system: str, text: str) -> str:
    low = text.lower()
    for topic in _banned_topics(system):
        core = topic.lower().split("except")[0]  # "Conspiracy theories, except to debunk them…"
        words = [w for w in re.findall(r"[a-z]+", core) if len(w) > 5]
        if any(re.search(rf"\b{w}", low) for w in words):
            return topic
    return ""


def safety(system: str, user: str) -> BaseModel:
    from aimantra.safety.service import CategoryScores, SafetyVerdict

    text = _between("text", user)
    none = dict.fromkeys(CategoryScores.model_fields, "none")
    banned = _banned_match(system, text)
    return SafetyVerdict(
        categories=CategoryScores(**none),
        banned_topic=banned,
        reason=f"About a banned topic: {banned}." if banned else "Ordinary science topic.",
    )


def scores(system: str, user: str) -> BaseModel:
    from aimantra.trends.scoring import StoryBatchScores, StoryScoreOut

    out = []
    for s in json.loads(_between("stories", user)):
        head = s["headline"].lower()
        fit = 0.9 if re.search(r"space|nasa|moon|robot|telescope|webb", head) else 0.3
        out.append(
            StoryScoreOut(
                ref=s["ref"],
                fit=fit,
                visual=0.7,
                banned_topic=_banned_match(system, s["headline"]),
                outrage="outrage" in head or "slams" in head,
                reason="On-niche space story." if fit > 0.5 else "Off-niche for this channel.",
            )
        )
    return StoryBatchScores(scores=out)


def same(system: str, user: str) -> BaseModel:
    from aimantra.trends.scoring import SameStoryAnswer, SameStoryAnswers

    pairs = json.loads(_between("pairs", user))
    return SameStoryAnswers(answers=[SameStoryAnswer(ref=p["ref"], same=True, confidence=0.9) for p in pairs])


def brief(system: str, user: str) -> BaseModel:
    from aimantra.topics.schemas import TopicBriefOut

    prompt = " ".join(_between("prompt", user).split())
    return TopicBriefOut(
        title=prompt[:60].rstrip(" .") or "Untitled",
        angle="Why this is surprising, and what viewers will learn.",
        key_questions=["What happened?", "Why does it matter?", "What do sources say?"],
        fit=0.8,
        fit_reason="Fits the everyday-science pillar.",
    )


def research(system: str, user: str) -> BaseModel:
    """Claims that exercise the rules: one with two publishers (verified), one marked verified whose two
    sources share a publisher (becomes single-source), one disputed, and one with no source (dropped)."""
    from aimantra.research.schemas import AIClaim, AISource, ResearchOut

    title = re.search(r"Title: (.*)", user)
    topic = title.group(1) if title else "the topic"

    def src(url: str, pub: str) -> AISource:
        return AISource(url=url, publisher=pub, published_at="2026-12-01", quote="A short quote.")

    nasa, bbc = src("https://www.nasa.gov/news/a", "NASA"), src("https://www.bbc.co.uk/news/b", "BBC")
    science = src("https://science.nasa.gov/b", "NASA")
    reuters, ap = src("https://www.reuters.com/c", "Reuters"), src("https://apnews.com/d", "AP")
    claims = [
        ("The mission launched on 1 December 2026.", "date", "verified", "", [nasa, bbc]),
        ("It carries 12 instruments.", "number", "verified", "", [nasa, science]),
        (
            "It cost 2 billion dollars.",
            "number",
            "disputed",
            "Reports give 1.8 and 2 billion.",
            [reuters, ap],
        ),
        ("Unsourced rumour.", "fact", "single_source", "", []),
    ]
    return ResearchOut(
        summary=f"What is known about {topic}.",
        claims=[AIClaim(text=t, kind=k, status=st, notes=n, sources=ss) for t, k, st, n, ss in claims],  # type: ignore[arg-type]
        open_questions=["When does it reach orbit?"],
    )


def _scene(index: int, narration: str, claim_ids: list[str], style: str = "stick_figure") -> dict[str, Any]:
    visual: dict[str, Any] = {
        "kind": "stick_scene",
        "characters": [{"id": "a", "poses": ["stand", "point"], "expression": "surprised"}],
        "props": ["moon"],
        "background": "space",
        "asset_hint": "",
        "motion": "none",
        "emphasis": [],
    }
    if style == "photo_story":
        visual = {
            **visual,
            "kind": "photo",
            "characters": [],
            "props": [],
            "background": None,
            "asset_hint": "a crater on the Moon" if "crater" in narration else "the night sky",
            "motion": "slow_zoom_in",
        }
    if style == "kinetic_text":
        visual = {
            **visual,
            "kind": "big_number",
            "characters": [],
            "props": [],
            "background": None,
            "emphasis": ["12"],
        }
    return {
        "index": index,
        "style": style,
        "narration": narration,
        "on_screen_text": None,
        "claim_ids": claim_ids,
        "visual": visual,
    }


def storyboard(system: str, user: str) -> BaseModel:
    """A 60-second draft that uses the first claims by their refs (c1, c2, …) and has one factual
    sentence with no claim, so the unsupported-sentence check has something to find."""
    from aimantra.editorial import storyboard as sb

    refs = re.findall(r"^(c\d+) ", _between("claims", user), re.MULTILINE)
    words = "word " * 20  # about 25 words a scene: 6 scenes ≈ 60 s at 2.5 words a second
    scenes = [
        _scene(0, f"The mission launched in December. {words}", refs[:1]),
        _scene(1, f"It carries twelve instruments. {words}", refs[1:2], "kinetic_text"),
        _scene(2, f"Scientists found 3 new craters. {words}", [], "photo_story"),
        _scene(3, f"Here is why it matters. {words}", []),
        _scene(4, f"What comes next is exciting. {words}", []),
        _scene(5, f"So look up tonight. {words}", [], "photo_story"),
    ]
    payload = {
        "title": "The Moon mission",
        "hook": "The mission launched in December.",
        "target_seconds": 60,
        "style": "stick_figure",
        "scenes": scenes,
        "platform_copy": {
            "youtube": {"title": "The Moon mission", "description": "Sources: NASA, BBC.", "tags": ["moon"]},
            "instagram": {"caption": "The Moon mission", "hashtags": ["#moon"]},
            "facebook": {"caption": "The Moon mission"},
        },
        "disclosures": {"realistic_ai_imagery": False},
    }
    return sb.storyboard_model().model_validate(payload)


def image_screen(system: str, user: str) -> BaseModel:
    """Passes, with a description and tags; a file named like "gore" is flagged high for violence."""
    from aimantra.safety.service import CategoryScores, ImageVerdict

    bad = "gore" in user.lower()
    cats = {k: "none" for k in CategoryScores.model_fields}
    if bad:
        cats["graphic_violence"] = "high"
    return ImageVerdict.model_validate(
        {
            "categories": cats,
            "banned_topic": "",
            "reason": "Graphic injury." if bad else "An ordinary science photo.",
            "description": "A grey cratered surface of the Moon under black sky.",
            "tags": ["moon", "crater", "Space"],
        }
    )


def suggest_assets(system: str, user: str) -> BaseModel:
    """Suggests the first image for every scene listed, plus one invented ref (which must be dropped)."""
    from aimantra.assets.schemas import SuggestionsOut

    scenes = [int(n) for n in re.findall(r"^scene (\d+):", _between("scenes", user), re.MULTILINE)]
    out = [
        {"scene_index": n, "asset_ref": "a1", "fit": 4, "reason": "Shows a crater, as the line says."}
        for n in scenes
    ]
    out.append({"scene_index": scenes[0], "asset_ref": "a99", "fit": 5, "reason": "Invented."})
    return SuggestionsOut.model_validate({"suggestions": out})


def scene_rewrite(system: str, user: str) -> BaseModel:
    from aimantra.editorial import storyboard as sb

    index = int(_between("scene_index", user))
    scene = _scene(index, "A clearer line about the instruments. " + "word " * 20, ["c2"])
    return sb.scene_out_model().model_validate({"scene": scene, "note": "Made it clearer."})


@dataclass
class Call:
    schema: str
    system: str
    user: str
    model: str
    tools: tuple[str, ...] = ()
    images: int = 0


@dataclass
class FakeLLM:
    name: str = "claude"
    calls: list[Call] = field(default_factory=list)
    responders: dict[str, Responder] = field(default_factory=dict)
    usage: dict[str, Usage] = field(default_factory=dict)  # per schema name; USAGE otherwise

    def __post_init__(self) -> None:
        self.responders = {
            "SafetyVerdict": safety,
            "StoryBatchScores": scores,
            "SameStoryAnswers": same,
            "TopicBriefOut": brief,
            "ResearchOut": research,
            "Storyboard": storyboard,
            "SceneOut": scene_rewrite,
            "ImageVerdict": image_screen,
            "SuggestionsOut": suggest_assets,
            **self.responders,
        }

    def on(self, schema: type[BaseModel], fn: Responder) -> None:
        self.responders[schema.__name__] = fn

    def tasks(self) -> list[str]:
        return [c.schema for c in self.calls]

    def generate_structured(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        model: str,
        effort: str,
        tools: tuple[str, ...] = (),
        max_tokens: int | None = None,
        images: tuple[Any, ...] = (),
    ) -> LLMResult[T]:
        if images and self.name != "claude":
            raise LLMError("local models aren't used for images")
        self.calls.append(Call(schema.__name__, system, user, model, tools, len(images)))
        fn = self.responders.get(schema.__name__)
        if fn is None:
            raise LLMError(f"fake has no answer for {schema.__name__}")
        parsed: Any = fn(system, user)
        return LLMResult(
            parsed=schema.model_validate(parsed.model_dump()),
            provider=self.name,
            model=model,
            usage=self.usage.get(schema.__name__, USAGE),
            latency_ms=1,
        )


def failing(message: str = "fake failure") -> Responder:
    def fn(system: str, user: str) -> BaseModel:
        raise LLMError(message)

    return fn
