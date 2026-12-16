"""The asset library (F7): upload, screen, describe and frame images, and pick them for scenes.

Rules (docs/02 F7, docs/05 F7):
- the file type comes from the content; size and dimensions are limited; metadata is stripped;
- every asset has a provenance record, and one that is incomplete can't be used in a scene;
- every image goes through the safety screen; until it passes (or an Owner or Reviewer clears a
  "review") it can't be used, and a blocked image never can;
- pictures are chosen for the approved script's photo and illustration scenes, with a 9:16 focus
  point and zoom; AI suggestions come with reasons and are only suggestions."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aimantra.assets import audio_files, images
from aimantra.assets.models import Asset, AssetSafety, Origin, SceneAsset
from aimantra.assets.schemas import (
    AssetMetaIn,
    AssetOut,
    Crop,
    SceneAssetIn,
    SceneVisual,
    SuggestionOut,
    SuggestionsOut,
    SuggestResult,
    VisualsOut,
)
from aimantra.channels.service import get_channel
from aimantra.core.costs import BudgetExceeded
from aimantra.core.db import utcnow
from aimantra.core.errors import AppError
from aimantra.core.logging import get_logger
from aimantra.core.storage import storage
from aimantra.editorial.models import ContentItem, ContentVersion
from aimantra.identity.models import Role, User
from aimantra.identity.service import record
from aimantra.providers import llm
from aimantra.safety import service as safety
from aimantra.topics.models import TopicPrompt
from aimantra.trends.models import Story

log = get_logger(__name__)

USABLE_SAFETY = (AssetSafety.passed, AssetSafety.cleared)
PICTURE_KINDS = ("photo", "illustration")
MAX_CANDIDATES = 12  # images sent with one suggestion request
EDITABLE_STAGES = ("production",)  # pictures are chosen once the script is approved (spend after approval)


# --- reading ---------------------------------------------------------------------------------------


def asset_for(db: Session, asset_id: uuid.UUID) -> Asset:
    a = db.get(Asset, asset_id)
    if a is None:
        raise AppError(404, "not_found", "No such asset.")
    return a


def _noun(a: Asset) -> str:
    return "music track" if a.kind == "music" else "image"


def provenance_problem(a: Asset) -> str | None:
    """Why the provenance record isn't complete, or None. An asset with a problem can't be used."""
    n = _noun(a)
    if a.origin == Origin.licensed:
        if not a.licence.strip():
            return f"A licensed {n} needs the licence (for example the stock site's licence name)."
        if not (a.source_url or a.credit.strip()):
            return f"A licensed {n} needs where it came from: a link or a credit."
    if a.origin == Origin.public_domain and not a.source_url:
        return f"A public-domain {n} needs a link to where it was found."
    if a.origin == Origin.generated and not a.licence.strip():
        return f"A generated {n} needs the model and its terms in the licence field."
    return None


def usable(a: Asset) -> bool:
    return a.removed_at is None and provenance_problem(a) is None and a.safety_status in USABLE_SAFETY


def why_unusable(a: Asset) -> str | None:
    n = _noun(a)
    if a.removed_at is not None:
        return f"This {n} was removed from the library."
    if (p := provenance_problem(a)) is not None:
        return p
    if a.kind == "music" and a.safety_status == AssetSafety.review:
        return "Music isn't checked by AI: an Owner or Reviewer listens to it and clears it first."
    return {
        AssetSafety.pending: f"The {n} hasn't been safety-checked yet.",
        AssetSafety.review: "The safety check asked for a person to look; an Owner or Reviewer can clear it.",
        AssetSafety.blocked: f"The safety check blocked this {n}.",
    }.get(a.safety_status)


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {u.id: u.name or u.email for u in db.scalars(select(User).where(User.id.in_(ids)))}


def outs(db: Session, assets: list[Asset]) -> list[AssetOut]:
    names = _names(db, {a.uploaded_by for a in assets})
    ids = [a.id for a in assets]
    uses: dict[uuid.UUID, int] = {}
    if ids:
        from aimantra.audio.models import AudioTrack

        for aid, n in db.execute(
            select(SceneAsset.asset_id, func.count())
            .where(SceneAsset.asset_id.in_(ids))
            .group_by(SceneAsset.asset_id)
        ).all():
            uses[aid] = uses.get(aid, 0) + n
        for mid, n in db.execute(
            select(AudioTrack.music_asset_id, func.count())
            .where(AudioTrack.music_asset_id.in_(ids))
            .group_by(AudioTrack.music_asset_id)
        ).all():
            if mid is not None:
                uses[mid] = uses.get(mid, 0) + n
    return [
        AssetOut(
            id=a.id,
            kind=a.kind,
            mime=a.mime,
            width=a.width,
            height=a.height,
            duration_ms=a.duration_ms,
            bytes=a.bytes,
            filename=a.filename,
            origin=a.origin.value,
            licence=a.licence,
            source_url=a.source_url,
            credit=a.credit,
            tags=a.tags,
            description=a.description,
            safety_status=a.safety_status.value,
            safety_reason=a.safety_reason,
            provenance_ok=provenance_problem(a) is None,
            provenance_problem=provenance_problem(a),
            usable=usable(a),
            uploaded_by=a.uploaded_by,
            uploaded_by_name=names.get(a.uploaded_by, ""),
            created_at=a.created_at,
            removed=a.removed_at is not None,
            used_in=uses.get(a.id, 0),
        )
        for a in assets
    ]


def out(db: Session, a: Asset) -> AssetOut:
    return outs(db, [a])[0]


def library(
    db: Session,
    *,
    q: str = "",
    tag: str = "",
    usable_only: bool = False,
    removed: bool = False,
    kind: str = "",
) -> list[AssetOut]:
    stmt = select(Asset).order_by(Asset.created_at.desc())
    if kind:
        stmt = stmt.where(Asset.kind == kind)
    stmt = stmt.where(Asset.removed_at.is_not(None) if removed else Asset.removed_at.is_(None))
    rows = list(db.scalars(stmt))
    if q:
        needle = q.lower()
        rows = [
            a
            for a in rows
            if needle in a.description.lower()
            or needle in a.filename.lower()
            or needle in a.credit.lower()
            or any(needle in t for t in a.tags)
        ]
    if tag:
        rows = [a for a in rows if tag.lower() in a.tags]
    if usable_only:
        rows = [a for a in rows if usable(a)]
    return outs(db, rows)


# --- changing --------------------------------------------------------------------------------------


def _tags(raw: list[str]) -> list[str]:
    seen: list[str] = []
    for t in raw:
        t = " ".join(t.lower().strip().lstrip("#").split())[:40]
        if t and t not in seen:
            seen.append(t)
    return seen[:20]


def upload(db: Session, *, actor: User, raw: bytes, filename: str, meta: AssetMetaIn) -> Asset:
    """Check, clean and store an image or a music track. The caller commits and then, for an image,
    queues the safety screen."""
    if not audio_files.looks_like_image(raw):
        try:
            return _upload_music(db, actor=actor, music=audio_files.clean(raw), filename=filename, meta=meta)
        except AppError as e:
            if e.code != "unsupported_type":
                raise
            raise AppError(
                415,
                "unsupported_type",
                "Upload a JPEG, PNG or WebP picture, or music as MP3, WAV, M4A, FLAC or OGG.",
            ) from None
    cleaned = images.clean(raw)
    existing = db.scalar(select(Asset).where(Asset.sha256 == cleaned.sha256))
    if existing is not None:
        raise AppError(
            409, "duplicate", f"This image is already in the library ({existing.filename or 'unnamed'})."
        )
    key = f"assets/{cleaned.sha256[:2]}/{cleaned.sha256}.{cleaned.ext}"
    thumb_key = f"assets/thumbs/{cleaned.sha256}.jpg"
    st = storage()
    st.put(key, cleaned.data)
    st.put(thumb_key, cleaned.thumb)
    a = Asset(
        kind="image",
        path=key,
        thumb_path=thumb_key,
        mime=cleaned.mime,
        width=cleaned.width,
        height=cleaned.height,
        bytes=len(cleaned.data),
        sha256=cleaned.sha256,
        filename=(filename or "")[:255],
        origin=Origin(meta.origin),
        licence=meta.licence.strip() or ("Own work" if meta.origin == "own" else ""),
        source_url=str(meta.source_url) if meta.source_url else None,
        credit=meta.credit.strip(),
        tags=_tags(meta.tags),
        description=meta.description.strip(),
        safety_status=AssetSafety.pending,
        uploaded_by=actor.id,
    )
    db.add(a)
    db.flush()
    record(
        db,
        "asset.uploaded",
        actor=actor,
        subject_type="asset",
        subject_id=a.id,
        data={"file": a.filename, "origin": a.origin.value, "size": f"{a.width} x {a.height}"},
    )
    return a


def _upload_music(
    db: Session, *, actor: User, music: audio_files.CleanedAudio, filename: str, meta: AssetMetaIn
) -> Asset:
    """Music isn't screened by AI: it waits in "review" until an Owner or Reviewer has listened to it
    (a missing check means review, never pass)."""
    existing = db.scalar(select(Asset).where(Asset.sha256 == music.sha256))
    if existing is not None:
        raise AppError(
            409, "duplicate", f"This music is already in the library ({existing.filename or 'unnamed'})."
        )
    key = f"assets/{music.sha256[:2]}/{music.sha256}.{music.ext}"
    storage().put(key, music.data)
    a = Asset(
        kind="music",
        path=key,
        thumb_path=None,
        mime=music.mime,
        duration_ms=music.duration_ms,
        bytes=len(music.data),
        sha256=music.sha256,
        filename=(filename or "")[:255],
        origin=Origin(meta.origin),
        licence=meta.licence.strip() or ("Own work" if meta.origin == "own" else ""),
        source_url=str(meta.source_url) if meta.source_url else None,
        credit=meta.credit.strip(),
        tags=_tags(meta.tags),
        description=meta.description.strip(),
        safety_status=AssetSafety.review,
        safety_reason="Music isn't checked by AI: an Owner or Reviewer listens to it and clears it.",
        uploaded_by=actor.id,
    )
    db.add(a)
    db.flush()
    record(
        db,
        "asset.uploaded",
        actor=actor,
        subject_type="asset",
        subject_id=a.id,
        data={
            "file": a.filename,
            "origin": a.origin.value,
            "kind": "music",
            "seconds": music.duration_ms // 1000,
        },
    )
    return a


def screen(db: Session, asset_id: uuid.UUID) -> str:
    """The safety screen job: classify the image, and keep the AI's description and tags as a start
    (the uploader's own words win)."""
    a = db.get(Asset, asset_id, populate_existing=True)
    if a is None or a.safety_status != AssetSafety.pending or a.kind != "image":
        return "skipped"
    try:
        image = llm.Image("image/jpeg", images.for_screen(storage().get(a.path)))
    except OSError as e:
        a.safety_status, a.safety_reason = AssetSafety.review, f"The file couldn't be read ({e})."
        db.commit()
        return "review"
    note = (
        f"File name: {a.filename}\nUploader's notes: {a.description or '(none)'}\nTags: {', '.join(a.tags)}"
    )
    outcome, verdict = safety.check_image(
        db,
        subject_type="asset",
        subject_id=a.id,
        image=image,
        note=note,
        banned_topics=get_channel(db).banned_topics,
        user_id=a.uploaded_by,
    )
    a.safety_status = {
        "pass": AssetSafety.passed,
        "review": AssetSafety.review,
        "block": AssetSafety.blocked,
    }[outcome.decision]
    a.safety_reason = outcome.reason
    if verdict is not None:
        if not a.description:
            a.description = verdict.description.strip()[:2000]
        a.tags = _tags([*a.tags, *verdict.tags])
    record(
        db,
        "asset.screened",
        actor=None,
        subject_type="asset",
        subject_id=a.id,
        data={"decision": outcome.decision, "reason": outcome.reason},
    )
    db.commit()
    log.info("asset_screened", asset=str(a.id), decision=outcome.decision)
    return outcome.decision


def update_meta(db: Session, *, actor: User, asset_id: uuid.UUID, body: AssetMetaIn) -> Asset:
    a = asset_for(db, asset_id)
    if a.removed_at is not None:
        raise AppError(409, "removed", "This image was removed; restore it first.")
    before = {
        "origin": a.origin.value,
        "licence": a.licence,
        "source_url": a.source_url,
        "credit": a.credit,
        "tags": a.tags,
        "description": a.description,
    }
    a.origin = Origin(body.origin)
    a.licence = body.licence.strip()
    a.source_url = str(body.source_url) if body.source_url else None
    a.credit = body.credit.strip()
    a.tags = _tags(body.tags)
    a.description = body.description.strip()
    after = {
        "origin": a.origin.value,
        "licence": a.licence,
        "source_url": a.source_url,
        "credit": a.credit,
        "tags": a.tags,
        "description": a.description,
    }
    changed = {k: {"from": before[k], "to": after[k]} for k in after if before[k] != after[k]}
    if changed:
        record(
            db, "asset.updated", actor=actor, subject_type="asset", subject_id=a.id, data={"changes": changed}
        )
    return a


def clear_review(db: Session, *, actor: User, asset_id: uuid.UUID, note: str) -> Asset:
    """An Owner or Reviewer looked at an image the screen sent for review and allows it. A blocked
    image can't be cleared."""
    if actor.role not in (Role.owner, Role.reviewer):
        raise AppError(403, "forbidden", "Only an Owner or Reviewer can clear an image.")
    a = asset_for(db, asset_id)
    if a.safety_status != AssetSafety.review:
        raise AppError(409, "not_in_review", "Only an image waiting for review can be cleared.")
    if not note.strip():
        raise AppError(422, "note_required", "Say what you checked.")
    a.safety_status = AssetSafety.cleared
    a.safety_reason = f"Cleared by {actor.name or actor.email}: {note.strip()[:500]}"
    record(
        db,
        "asset.cleared",
        actor=actor,
        subject_type="asset",
        subject_id=a.id,
        data={"note": note.strip()[:500], "screen_said": a.safety_reason},
    )
    return a


def rescreen(db: Session, *, actor: User, asset_id: uuid.UUID) -> Asset:
    a = asset_for(db, asset_id)
    if a.kind != "image":
        raise AppError(409, "not_screened", "Music isn't checked by AI; an Owner or Reviewer clears it.")
    if a.safety_status not in (AssetSafety.review, AssetSafety.pending):
        raise AppError(409, "not_in_review", "Only an image waiting for review can be checked again.")
    a.safety_status, a.safety_reason = AssetSafety.pending, None
    record(db, "asset.rescreen_requested", actor=actor, subject_type="asset", subject_id=a.id, data={})
    return a


def remove(db: Session, *, actor: User, asset_id: uuid.UUID) -> Asset:
    a = asset_for(db, asset_id)
    if actor.role != Role.owner and a.uploaded_by != actor.id:
        raise AppError(403, "forbidden", "Only the person who uploaded it, or the Owner, can remove it.")
    if a.removed_at is None:
        a.removed_at, a.removed_by = utcnow(), actor.id
        record(
            db, "asset.removed", actor=actor, subject_type="asset", subject_id=a.id, data={"file": a.filename}
        )
    return a


def restore(db: Session, *, actor: User, asset_id: uuid.UUID) -> Asset:
    a = asset_for(db, asset_id)
    if a.removed_at is not None:
        a.removed_at, a.removed_by = None, None
        record(
            db,
            "asset.restored",
            actor=actor,
            subject_type="asset",
            subject_id=a.id,
            data={"file": a.filename},
        )
    return a


# --- scenes ----------------------------------------------------------------------------------------


def _approved_version(db: Session, item: ContentItem) -> ContentVersion | None:
    """The version pictures are chosen for: the latest version, once it has been approved."""
    from aimantra.editorial.service import _approval, latest_version

    v = latest_version(db, item.id)
    if v is None:
        return None
    a = _approval(db, v)
    return v if a is not None and a.decision.value == "approved" else None


def _why_not_editable(db: Session, item: ContentItem) -> tuple[ContentVersion | None, str | None]:
    v = _approved_version(db, item)
    if v is None:
        return None, "Pictures are chosen once the script is approved."
    if item.status.value not in EDITABLE_STAGES:
        return v, "Pictures can be changed only while the video is in Production."
    return v, None


def prompt_asset_ids(db: Session, item: ContentItem) -> list[uuid.UUID]:
    story = db.get(Story, item.story_id)
    prompt = db.get(TopicPrompt, story.prompt_id) if story and story.prompt_id else None
    return [uuid.UUID(x) for x in (prompt.asset_ids if prompt else [])]


def visuals(db: Session, item_id: uuid.UUID) -> VisualsOut | None:
    from aimantra.editorial.service import item_for

    item = item_for(db, item_id)
    v, why = _why_not_editable(db, item)
    if v is None:
        return None
    rows = {r.scene_index: r for r in db.scalars(select(SceneAsset).where(SceneAsset.version_id == v.id))}
    assets = {
        a.id: a for a in db.scalars(select(Asset).where(Asset.id.in_([r.asset_id for r in rows.values()])))
    }
    asset_outs = {o.id: o for o in outs(db, list(assets.values()))}
    from aimantra.assets import pictures

    made = pictures.made_for(db, v.id)
    scenes = []
    for s in v.payload["scenes"]:
        r = rows.get(s["index"])
        scenes.append(
            SceneVisual(
                scene_index=s["index"],
                style=s["style"],
                narration=s["narration"],
                hint=_hint(s),
                needs_picture=s["visual"]["kind"] in PICTURE_KINDS,
                asset=asset_outs.get(r.asset_id) if r else None,
                crop=Crop(**r.crop) if r else None,
                can_make=s["visual"]["kind"] == "illustration",
                made=made.get(s["index"], []),
            )
        )
    return VisualsOut(
        version_id=v.id,
        version_number=v.number,
        editable=why is None,
        why_not=why,
        scenes=scenes,
        prompt_asset_ids=prompt_asset_ids(db, item),
        make=pictures.make_info(db),
    )


def _picture_scene(v: ContentVersion, scene_index: int) -> dict[str, Any]:
    scene = next((s for s in v.payload["scenes"] if s["index"] == scene_index), None)
    if scene is None:
        raise AppError(404, "not_found", "No such scene.")
    if scene["visual"]["kind"] not in PICTURE_KINDS:
        raise AppError(409, "no_picture", "This scene is drawn or animated text; it doesn't use a picture.")
    return dict(scene)


def assign(
    db: Session, *, actor: User, item_id: uuid.UUID, scene_index: int, body: SceneAssetIn
) -> SceneAsset:
    from aimantra.editorial.service import item_for

    item = item_for(db, item_id)
    v, why = _why_not_editable(db, item)
    if v is None or why:
        raise AppError(409, "not_editable", why or "Pictures are chosen once the script is approved.")
    _picture_scene(v, scene_index)
    a = asset_for(db, body.asset_id)
    if a.kind != "image":
        raise AppError(422, "not_image", "Only a picture can be used for a scene.")
    if (problem := why_unusable(a)) is not None:
        raise AppError(409, "asset_unusable", problem)
    row = db.scalar(
        select(SceneAsset).where(SceneAsset.version_id == v.id, SceneAsset.scene_index == scene_index)
    )
    before = {"asset": str(row.asset_id), "crop": row.crop} if row else None
    if row is None:
        row = SceneAsset(
            version_id=v.id, scene_index=scene_index, asset_id=a.id, crop={}, assigned_by=actor.id
        )
        db.add(row)
    row.asset_id, row.crop, row.assigned_by = a.id, body.crop.model_dump(), actor.id
    db.flush()
    record(
        db,
        "scene.picture_set",
        actor=actor,
        subject_type="content_item",
        subject_id=item.id,
        data={
            "video": item.working_title,
            "scene": scene_index + 1,
            "asset": str(a.id),
            "file": a.filename,
            "crop": body.crop.model_dump(),
            "before": before,
        },
    )
    return row


def unassign(db: Session, *, actor: User, item_id: uuid.UUID, scene_index: int) -> None:
    from aimantra.editorial.service import item_for

    item = item_for(db, item_id)
    v, why = _why_not_editable(db, item)
    if v is None or why:
        raise AppError(409, "not_editable", why or "Pictures are chosen once the script is approved.")
    row = db.scalar(
        select(SceneAsset).where(SceneAsset.version_id == v.id, SceneAsset.scene_index == scene_index)
    )
    if row is not None:
        record(
            db,
            "scene.picture_cleared",
            actor=actor,
            subject_type="content_item",
            subject_id=item.id,
            data={"video": item.working_title, "scene": scene_index + 1, "asset": str(row.asset_id)},
        )
        db.delete(row)


def _hint(scene: dict[str, Any]) -> str:
    return str(scene["visual"].get("asset_hint") or scene["visual"].get("prompt") or "")


def _words(text: str) -> set[str]:
    return {w for w in "".join(c.lower() if c.isalnum() else " " for c in text).split() if len(w) > 3}


def _candidates(db: Session, item: ContentItem, scenes: list[dict[str, Any]]) -> list[Asset]:
    """Up to MAX_CANDIDATES usable images: the prompt's own first, then the best word overlap with the
    scenes, then the newest."""
    pool = [
        a
        for a in db.scalars(select(Asset).where(Asset.removed_at.is_(None), Asset.kind == "image"))
        if usable(a)
    ]
    own = set(prompt_asset_ids(db, item))
    want = set().union(*(_words(s["narration"] + " " + _hint(s)) for s in scenes))

    def rank(a: Asset) -> tuple[int, int, float]:
        overlap = len(want & _words(a.description + " " + " ".join(a.tags) + " " + a.filename))
        return (a.id in own, overlap, a.created_at.timestamp())

    return sorted(pool, key=rank, reverse=True)[:MAX_CANDIDATES]


def suggest(db: Session, *, actor: User, item_id: uuid.UUID) -> SuggestResult:
    """Ask Haiku, looking at the candidate pictures, which fits which picture scene."""
    from aimantra.editorial.service import item_for

    item = item_for(db, item_id)
    v, why = _why_not_editable(db, item)
    if v is None or why:
        raise AppError(409, "not_editable", why or "Pictures are chosen once the script is approved.")
    scenes = [s for s in v.payload["scenes"] if s["visual"]["kind"] in PICTURE_KINDS]
    if not scenes:
        raise AppError(409, "no_picture", "No scene in this script uses a picture.")
    cands = _candidates(db, item, scenes)
    if not cands:
        raise AppError(409, "no_assets", "There are no usable images in the library yet; upload some first.")
    refs = {f"a{i + 1}": a for i, a in enumerate(cands)}
    st = storage()
    pics = tuple(llm.Image("image/jpeg", st.get(a.thumb_path or a.path)) for a in cands)
    listing = "\n".join(
        f"{r}: {a.description or a.filename} [tags: {', '.join(a.tags)}]" for r, a in refs.items()
    )
    scene_text = "\n".join(
        f"scene {s['index'] + 1}: {s['narration']} (should show: {_hint(s) or 'see the narration'})"
        for s in scenes
    )
    try:
        result = llm.run(
            db,
            task="asset_suggest",
            user_text=f"<assets>\n{listing}\n</assets>\n<scenes>\n{scene_text}\n</scenes>",
            schema=SuggestionsOut,
            user_id=actor.id,
            subject_type="content_version",
            subject_id=v.id,
            content_item_id=item.id,
            images=pics,
        )
    except BudgetExceeded as e:
        raise AppError(409, "budget", str(e)) from None
    except llm.LLMError as e:
        raise AppError(502, "ai_failed", f"The AI couldn't suggest pictures ({e}).") from None
    valid = {s["index"] for s in scenes}
    by_id = {o.id: o for o in outs(db, cands)}
    picked: list[SuggestionOut] = []
    for s in result.parsed.suggestions:
        idx = s.scene_index - 1  # the AI sees scenes numbered from 1
        a = refs.get(s.asset_ref.strip().lower())
        if a is None or idx not in valid:
            continue  # an invented ref or scene is dropped, never guessed at
        picked.append(SuggestionOut(scene_index=idx, asset=by_id[a.id], fit=s.fit, reason=s.reason.strip()))
    picked.sort(key=lambda p: (p.scene_index, -p.fit))
    record(
        db,
        "scene.pictures_suggested",
        actor=actor,
        subject_type="content_item",
        subject_id=item.id,
        data={"video": item.working_title, "considered": len(cands), "suggested": len(picked)},
    )
    return SuggestResult(
        suggestions=picked, considered=len(cands), cost_inr=float(result.cost_inr or Decimal(0))
    )
