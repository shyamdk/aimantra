"""The storyboard contract (docs/03 §9.1): its schema, built from the renderer's catalog so the AI can
only choose what the renderer draws; its hash (what an approval is bound to); a field-by-field diff;
and the checks shown on every version (length against the target, claims behind factual sentences).

Claims are referred to by their id. The AI sees them as c1, c2, … (their position in the research
pack) and the service maps those to ids before anything is stored."""

from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

CATALOG_PATH = Path(__file__).resolve().parents[3] / "config" / "renderer_catalog.json"
WORDS_PER_SECOND = 2.0  # narration pace used for the length estimate: the default Kokoro voice (D33)
LENGTH_TOLERANCE = 0.10  # ±10 % of the target, as the render check (docs/03 §9.4)
MAX_SCENES = 20


@lru_cache
def catalog() -> dict[str, Any]:
    return json.loads(CATALOG_PATH.read_text())  # type: ignore[no-any-return]


def _one_of(values: list[str] | tuple[str, ...]) -> Any:
    """Literal["a", "b", …] from a list known only at run time (typed Any: built from the catalog)."""
    return Literal.__getitem__(tuple(values))


def _lit(name: str) -> Any:
    return _one_of(catalog()[name])


def _list(of: Any) -> Any:
    return list.__class_getitem__(of)


def _optional(of: Any) -> Any:
    return of | None


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _models() -> dict[str, type[BaseModel]]:
    """Build the schema classes once, with enums from the catalog."""
    Style = _lit("styles")
    Character = create_model(
        "Character",
        __base__=_Strict,
        id=(str, Field(max_length=8)),
        poses=(_list(_lit("poses")), Field(min_length=1, max_length=4)),
        expression=(_lit("expressions"), ...),
    )
    kinds = ("stick_scene", "photo", "illustration", *catalog()["text_visuals"])
    Visual = create_model(
        "Visual",
        __base__=_Strict,
        kind=(_one_of(kinds), ...),
        characters=(_list(Character), Field(max_length=3)),
        props=(_list(_lit("props")), Field(max_length=4)),
        background=(_optional(_lit("backgrounds")), ...),
        asset_hint=(str, Field(max_length=200)),
        motion=(_lit("motions"), ...),
        emphasis=(list[str], Field(max_length=4)),
    )
    Scene = create_model(
        "Scene",
        __base__=_Strict,
        index=(int, ...),
        style=(Style, ...),
        narration=(str, Field(max_length=600)),
        on_screen_text=(str | None, Field(max_length=120)),
        claim_ids=(list[str], Field(max_length=6)),
        visual=(Visual, ...),
    )
    YouTube = create_model(
        "YouTubeCopy",
        __base__=_Strict,
        title=(str, Field(max_length=100)),
        description=(str, Field(max_length=5000)),
        tags=(list[str], Field(max_length=30)),
    )
    Instagram = create_model(
        "InstagramCopy",
        __base__=_Strict,
        caption=(str, Field(max_length=2200)),
        hashtags=(list[str], Field(max_length=30)),
    )
    Facebook = create_model("FacebookCopy", __base__=_Strict, caption=(str, Field(max_length=5000)))
    PlatformCopy = create_model(
        "PlatformCopy",
        __base__=_Strict,
        youtube=(YouTube, ...),
        instagram=(Instagram, ...),
        facebook=(Facebook, ...),
    )
    Disclosures = create_model("Disclosures", __base__=_Strict, realistic_ai_imagery=(bool, ...))
    Storyboard = create_model(
        "Storyboard",
        __base__=_Strict,
        title=(str, Field(min_length=1, max_length=100)),
        hook=(str, Field(max_length=300)),
        target_seconds=(int, Field(ge=15, le=180)),
        style=(Style, ...),
        scenes=(_list(Scene), Field(min_length=1, max_length=MAX_SCENES)),
        platform_copy=(PlatformCopy, ...),
        disclosures=(Disclosures, ...),
    )
    SceneOut = create_model("SceneOut", __base__=_Strict, scene=(Scene, ...), note=(str, ...))
    return {"Storyboard": Storyboard, "Scene": Scene, "SceneOut": SceneOut}


@lru_cache
def models() -> dict[str, type[BaseModel]]:
    return _models()


def storyboard_model() -> type[BaseModel]:
    return models()["Storyboard"]


def scene_out_model() -> type[BaseModel]:
    return models()["SceneOut"]


def validate(payload: dict[str, Any]) -> dict[str, Any]:
    """Check a storyboard against the schema and renumber its scenes. Raises pydantic's ValidationError."""
    sb = storyboard_model().model_validate(payload).model_dump(mode="json")
    for n, scene in enumerate(sb["scenes"]):
        scene["index"] = n
    return sb


def payload_hash(payload: dict[str, Any]) -> str:
    """sha256 of the canonical JSON: the exact thing an approval is bound to."""
    canon = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canon.encode()).hexdigest()


# ---------------------------------------------------------------- diff


def diff(old: Any, new: Any, path: str = "") -> list[dict[str, Any]]:
    """Changed leaves as {path, before, after}; lists compare item by item (scenes by position)."""
    if isinstance(old, dict) and isinstance(new, dict):
        out: list[dict[str, Any]] = []
        for k in sorted(set(old) | set(new)):
            out += diff(old.get(k), new.get(k), f"{path}.{k}" if path else str(k))
        return out
    if isinstance(old, list) and isinstance(new, list) and any(isinstance(x, dict) for x in old + new):
        out = []
        for i in range(max(len(old), len(new))):
            out += diff(old[i] if i < len(old) else None, new[i] if i < len(new) else None, f"{path}[{i}]")
        return out
    return [] if old == new else [{"path": path, "before": old, "after": new}]


# ---------------------------------------------------------------- checks

FACTUAL = re.compile(
    r"\d|\b(percent|per cent|million|billion|thousand|hundred|kilomet|metre|meter|degrees|years? ago|"
    r"discovered|found that|study|studies|scientists|researchers|according to|record|first|largest|"
    r"smallest|fastest|oldest)\b",
    re.IGNORECASE,
)


def seconds(payload: dict[str, Any]) -> float:
    words = sum(len(s["narration"].split()) for s in payload["scenes"])
    return round(words / WORDS_PER_SECOND, 1)


def checks(payload: dict[str, Any], claims: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Problems to show with a version. `claims` maps claim id → {status, text} for the research pack.
    Flags never block saving; reviewers see them before approving."""
    flags: list[dict[str, Any]] = []
    est, target = seconds(payload), payload["target_seconds"]
    if abs(est - target) > target * LENGTH_TOLERANCE:
        flags.append(
            {
                "kind": "length",
                "scene": None,
                "message": f"About {est:.0f} s of narration for a {target} s target (±10 %).",
            }
        )
    for s in payload["scenes"]:
        ids = s["claim_ids"]
        for cid in ids:
            c = claims.get(cid)
            if c is None:
                flags.append(
                    {
                        "kind": "unknown_claim",
                        "scene": s["index"],
                        "message": f"Claim {cid} isn't in the research.",
                    }
                )
            elif c["status"] == "removed":
                flags.append(
                    {
                        "kind": "removed_claim",
                        "scene": s["index"],
                        "message": "Uses a claim an editor removed.",
                    }
                )
            elif c["status"] in ("single_source", "disputed"):
                label = "a single-source" if c["status"] == "single_source" else "a disputed"
                flags.append(
                    {
                        "kind": c["status"],
                        "scene": s["index"],
                        "message": f"Relies on {label} claim: {c['text'][:80]}",
                    }
                )
        if not ids and FACTUAL.search(s["narration"]):
            flags.append(
                {
                    "kind": "unsupported",
                    "scene": s["index"],
                    "message": "Sounds factual but isn't linked to a claim.",
                }
            )
        if s["style"] == "stick_figure" and s["visual"]["kind"] != "stick_scene":
            flags.append(
                {
                    "kind": "visual",
                    "scene": s["index"],
                    "message": "A stick-figure scene needs a stick scene visual.",
                }
            )
        if s["visual"]["kind"] == "stick_scene" and not s["visual"]["characters"]:
            flags.append(
                {"kind": "visual", "scene": s["index"], "message": "The stick scene has no character."}
            )
    return flags
