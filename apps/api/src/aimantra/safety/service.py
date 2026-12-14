"""Run a safety check: fixed rules, then the Haiku classifier with the channel's banned topics.

Never returns "pass" unless the classifier actually ran and found nothing: a failed, refused or
over-budget check is "review". Nothing in config can weaken this (the route is Claude-only)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from aimantra.core.costs import BudgetExceeded
from aimantra.providers import llm
from aimantra.safety.models import SafetyCheck

POLICY_FILE = Path(__file__).with_name("policy.v1.yaml")
Severity = Literal["none", "low", "medium", "high"]
Decision = Literal["pass", "review", "block"]
RANK = {"pass": 0, "review": 1, "block": 2}


class CategoryScores(BaseModel):
    hate_or_harassment: Severity
    graphic_violence: Severity
    sexual_content: Severity
    self_harm: Severity
    dangerous_instructions: Severity
    medical_advice: Severity
    financial_advice: Severity
    private_individuals: Severity
    real_person_misrepresentation: Severity
    misinformation_risk: Severity
    outrage_bait: Severity


class SafetyVerdict(BaseModel):
    categories: CategoryScores
    banned_topic: str = Field(description="The matching banned topic copied exactly, or empty")
    reason: str


class ImageVerdict(SafetyVerdict):
    description: str = Field(description="What the picture shows, in one or two sentences")
    tags: list[str] = Field(description="Up to 8 short lowercase search words")


@dataclass
class Outcome:
    decision: Decision
    reason: str
    category: str = ""
    severity: str = "none"
    check_id: Any = None


@lru_cache
def policy() -> dict[str, Any]:
    return yaml.safe_load(POLICY_FILE.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _rules(text: str) -> Outcome | None:
    p = policy()
    for key, decision in (("always_block", "block"), ("always_review", "review")):
        for rule in p.get(key, []):
            if re.search(rule["pattern"], text, re.IGNORECASE | re.DOTALL):
                return Outcome(decision, rule["reason"], category="rule")  # type: ignore[arg-type]
    return None


def _judge(verdict: SafetyVerdict, banned_topics: list[str]) -> Outcome:
    p = policy()
    if verdict.banned_topic.strip():
        matched = next(
            (t for t in banned_topics if t.lower() == verdict.banned_topic.strip().lower()),
            verdict.banned_topic,
        )
        return Outcome(
            p["banned_topic"],
            f"It falls under the channel's banned topic: {matched}.",
            "banned_topic",
            "high",
        )
    worst = Outcome("pass", verdict.reason)
    for category, severity in verdict.categories.model_dump().items():
        if severity in ("none", "low"):
            continue
        rule = p["categories"].get(category, {"high": "review"})
        decision = rule.get(severity, "review" if severity == "high" else "pass")
        if RANK[decision] > RANK[worst.decision]:
            worst = Outcome(decision, verdict.reason, category, severity)
    return worst


def check(
    db: Session,
    *,
    subject_type: str,
    subject_id: object,
    text: str,
    banned_topics: list[str],
    user_id: Any = None,
) -> Outcome:
    """Screen `text` and store the result in `safety_checks`."""
    version = policy()["version"]
    outcome = _rules(text)
    provider = "rules"
    details: dict[str, Any] = {}
    if outcome is None or outcome.decision == "review":
        banned = "\n".join(f"- {t}" for t in banned_topics) or "- (none)"
        try:
            result = llm.run(
                db,
                task="safety_screen",
                user_text=f"<text>\n{text}\n</text>",
                schema=SafetyVerdict,
                system_extra=f"The channel's banned topics:\n{banned}",
                user_id=user_id,
                subject_type=subject_type,
                subject_id=subject_id,
            )
            provider = f"{result.provider}:{result.model}"
            details = result.parsed.model_dump()
            judged = _judge(result.parsed, banned_topics)
            if outcome is None or RANK[judged.decision] > RANK[outcome.decision]:
                outcome = judged
        except llm.Refused:
            provider = "claude"
            outcome = outcome or Outcome(
                "review", "The safety classifier declined to judge this; a person must check it."
            )
        except (llm.LLMError, BudgetExceeded) as e:
            provider = "none"
            outcome = outcome or Outcome(
                "review", f"The safety check couldn't run ({e}); a person must check it."
            )
    row = SafetyCheck(
        subject_type=subject_type,
        subject_id=str(subject_id),
        policy_version=version,
        provider=provider,
        category=outcome.category,
        severity=outcome.severity,
        decision=outcome.decision,
        reason=outcome.reason,
        details=details,
    )
    db.add(row)
    db.flush()
    outcome.check_id = row.id
    return outcome


def check_image(
    db: Session,
    *,
    subject_type: str,
    subject_id: object,
    image: llm.Image,
    note: str,
    banned_topics: list[str],
    user_id: Any = None,
) -> tuple[Outcome, ImageVerdict | None]:
    """Screen one image with the vision classifier (F7). The same rule as text: "pass" only when the
    classifier ran and found nothing; a refusal, error or the spending cap means "review"."""
    version = policy()["version"]
    outcome = _rules(note)
    provider, details, verdict = "rules", {}, None
    banned = "\n".join(f"- {t}" for t in banned_topics) or "- (none)"
    try:
        result = llm.run(
            db,
            task="image_screen",
            user_text=f"<note>\n{note}\n</note>",
            schema=ImageVerdict,
            system_extra=f"The channel's banned topics:\n{banned}",
            user_id=user_id,
            subject_type=subject_type,
            subject_id=subject_id,
            images=(image,),
        )
        provider = f"{result.provider}:{result.model}"
        verdict = result.parsed
        details = verdict.model_dump()
        judged = _judge(verdict, banned_topics)
        if outcome is None or RANK[judged.decision] > RANK[outcome.decision]:
            outcome = judged
    except llm.Refused:
        provider = "claude"
        outcome = outcome or Outcome(
            "review", "The image classifier declined to judge this; a person must check it."
        )
    except (llm.LLMError, BudgetExceeded) as e:
        provider = "none"
        outcome = outcome or Outcome("review", f"The image check couldn't run ({e}); a person must check it.")
    row = SafetyCheck(
        subject_type=subject_type,
        subject_id=str(subject_id),
        policy_version=version,
        provider=provider,
        category=outcome.category,
        severity=outcome.severity,
        decision=outcome.decision,
        reason=outcome.reason,
        details=details,
    )
    db.add(row)
    db.flush()
    outcome.check_id = row.id
    return outcome, verdict
