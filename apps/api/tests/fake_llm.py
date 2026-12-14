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


@dataclass
class Call:
    schema: str
    system: str
    user: str
    model: str


@dataclass
class FakeLLM:
    name: str = "claude"
    calls: list[Call] = field(default_factory=list)
    responders: dict[str, Responder] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.responders = {
            "SafetyVerdict": safety,
            "StoryBatchScores": scores,
            "SameStoryAnswers": same,
            "TopicBriefOut": brief,
            **self.responders,
        }

    def on(self, schema: type[BaseModel], fn: Responder) -> None:
        self.responders[schema.__name__] = fn

    def tasks(self) -> list[str]:
        return [c.schema for c in self.calls]

    def generate_structured(
        self, *, system: str, user: str, schema: type[T], model: str, effort: str
    ) -> LLMResult[T]:
        self.calls.append(Call(schema.__name__, system, user, model))
        fn = self.responders.get(schema.__name__)
        if fn is None:
            raise LLMError(f"fake has no answer for {schema.__name__}")
        parsed: Any = fn(system, user)
        return LLMResult(
            parsed=schema.model_validate(parsed.model_dump()),
            provider=self.name,
            model=model,
            usage=USAGE,
            latency_ms=1,
        )


def failing(message: str = "fake failure") -> Responder:
    def fn(system: str, user: str) -> BaseModel:
        raise LLMError(message)

    return fn
