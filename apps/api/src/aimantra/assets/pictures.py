"""Make picture (F7, D34): draw an illustrated scene with the image provider (the free local model).

Only `illustration` scenes of the approved script can be drawn: making photo-like pictures of real
events would mislead. The picture goes into the library as a generated asset with its provenance filled
in, and gets the same safety screen as an upload. Nothing is put on a scene until a person presses
"Use this", which is the check that the picture matches the story (the model may draw the usual look of
a thing, not the one in the script)."""

from __future__ import annotations

import secrets
import uuid
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from aimantra.assets import images
from aimantra.assets.models import Asset, AssetSafety, Origin, PictureRequest, PictureStatus
from aimantra.assets.schemas import MakeInfo, PictureOut
from aimantra.channels.service import get_channel
from aimantra.core import costs, flags
from aimantra.core.db import utcnow
from aimantra.core.errors import AppError
from aimantra.core.logging import get_logger
from aimantra.core.storage import storage
from aimantra.editorial.models import ContentVersion
from aimantra.identity.models import User
from aimantra.identity.service import record
from aimantra.providers import image

log = get_logger(__name__)

FLAG = "picture_generation"
WIDTH, HEIGHT = 720, 1280  # 9:16 at the library's minimum short side
# Used when the channel has no illustrated style of its own (Settings → Channel); the style spike S4 used.
DEFAULT_STYLE = (
    "flat storybook illustration, bold clean outlines, soft muted green and cream palette, gentle "
    "lighting, simple shapes, vertical 9:16 composition, no text, no watermark"
)
SHOWN = 4  # attempts listed per scene
RUNNING = (PictureStatus.queued, PictureStatus.working)


def style(db: Session) -> str:
    return str(get_channel(db).style_defaults.get("illustrated_style_prompt") or "").strip() or DEFAULT_STYLE


def make_info(db: Session) -> MakeInfo:
    enabled = flags.is_enabled(db, FLAG)
    return MakeInfo(enabled=enabled, problem=image.provider().problem() if enabled else None, style=style(db))


def _scene(v: ContentVersion, scene_index: int) -> dict[str, object]:
    scene = next((s for s in v.payload["scenes"] if s["index"] == scene_index), None)
    if scene is None:
        raise AppError(404, "not_found", "No such scene.")
    if scene["visual"]["kind"] != "illustration":
        raise AppError(
            409,
            "not_illustration",
            "Only illustrated scenes can be drawn. Photo scenes need a real photo from the library.",
        )
    return dict(scene)


def request(db: Session, *, actor: User, item_id: uuid.UUID, scene_index: int) -> PictureRequest:
    """Queue one picture for a scene. The caller commits, then queues the job."""
    from aimantra.assets.service import _hint, _why_not_editable
    from aimantra.editorial.service import item_for

    if not flags.is_enabled(db, FLAG):
        raise AppError(
            409,
            "flag_off",
            "Making pictures is switched off. An Owner can turn on picture_generation in Settings → "
            "Feature flags.",
        )
    item = item_for(db, item_id)
    v, why = _why_not_editable(db, item)
    if v is None or why:
        raise AppError(409, "not_editable", why or "Pictures are chosen once the script is approved.")
    scene = _scene(v, scene_index)
    busy = db.scalar(
        select(PictureRequest.id).where(
            PictureRequest.version_id == v.id,
            PictureRequest.scene_index == scene_index,
            PictureRequest.status.in_(RUNNING),
        )
    )
    if busy is not None:
        raise AppError(409, "busy", "A picture for this scene is already being made.")
    if (problem := image.provider().problem()) is not None:
        raise AppError(409, "setup", problem)
    hint = _hint(scene).strip().rstrip(".")
    if not hint:
        raise AppError(409, "no_hint", "This scene doesn't say what it should show. Edit the script first.")
    req = PictureRequest(
        item_id=item.id,
        version_id=v.id,
        scene_index=scene_index,
        status=PictureStatus.queued,
        prompt=f"{hint}. Style: {style(db)}",
        seed=secrets.randbelow(2**31),
        requested_by=actor.id,
    )
    db.add(req)
    db.flush()
    record(
        db,
        "picture.requested",
        actor=actor,
        subject_type="content_item",
        subject_id=item.id,
        data={"video": item.working_title, "scene": scene_index + 1, "seed": req.seed},
    )
    return req


def _fail(db: Session, req: PictureRequest, error: str) -> str:
    req.status, req.error, req.finished_at = PictureStatus.failed, error[:1000], utcnow()
    record(
        db,
        "picture.failed",
        actor=None,
        subject_type="content_item",
        subject_id=req.item_id,
        data={"scene": req.scene_index + 1, "error": error[:300]},
    )
    db.commit()
    return "failed"


def generate(db: Session, request_id: uuid.UUID) -> tuple[str, uuid.UUID | None]:
    """The job: make the picture, store it as a generated asset and record its ₹0 cost. Returns the
    outcome and the new asset, whose safety screen the caller queues."""
    req = db.get(PictureRequest, request_id, populate_existing=True)
    if req is None or req.status != PictureStatus.queued:
        return "skipped", None
    req.status = PictureStatus.working
    db.commit()
    p = image.provider()
    try:
        made = p.generate(req.prompt, width=WIDTH, height=HEIGHT, seed=req.seed)
    except image.ImageError as e:
        costs.record(
            db,
            provider=p.name,
            model=p.model,
            task="picture",
            prompt_version="",
            input_tokens=0,
            output_tokens=0,
            ok=False,
            user_id=req.requested_by,
            content_item_id=req.item_id,
            subject_type="picture_request",
            subject_id=req.id,
            units=1,
            unit_kind="images",
            usd_amount=Decimal(0),
        )
        return _fail(db, req, str(e)), None
    try:
        cleaned = images.clean(made.data)
    except AppError as e:
        return _fail(db, req, f"The picture couldn't be stored: {e}"), None
    a = db.scalar(select(Asset).where(Asset.sha256 == cleaned.sha256))
    if a is None:
        key = f"assets/{cleaned.sha256[:2]}/{cleaned.sha256}.{cleaned.ext}"
        thumb_key = f"assets/thumbs/{cleaned.sha256}.jpg"
        storage().put(key, cleaned.data)
        storage().put(thumb_key, cleaned.thumb)
        a = Asset(
            kind="image",
            path=key,
            thumb_path=thumb_key,
            mime=cleaned.mime,
            width=cleaned.width,
            height=cleaned.height,
            bytes=len(cleaned.data),
            sha256=cleaned.sha256,
            filename=f"scene-{req.scene_index + 1}-seed-{req.seed}.{cleaned.ext}",
            origin=Origin.generated,
            licence=made.licence,
            credit="AI-generated",
            tags=["ai-generated", "illustration"],
            description="",  # the safety screen describes what was actually drawn
            safety_status=AssetSafety.pending,
            uploaded_by=req.requested_by,
        )
        db.add(a)
        db.flush()
    costs.record(
        db,
        provider=made.provider,
        model=made.model,
        task="picture",
        prompt_version="",
        input_tokens=0,
        output_tokens=0,
        user_id=req.requested_by,
        content_item_id=req.item_id,
        subject_type="picture_request",
        subject_id=req.id,
        units=1,
        unit_kind="images",
        usd_amount=Decimal(0),
    )
    req.status, req.asset_id, req.model, req.seconds = PictureStatus.ready, a.id, made.model, made.seconds
    req.finished_at = utcnow()
    record(
        db,
        "picture.made",
        actor=None,
        subject_type="content_item",
        subject_id=req.item_id,
        data={"scene": req.scene_index + 1, "asset": str(a.id), "seconds": round(made.seconds, 1)},
    )
    db.commit()
    log.info("picture_made", request=str(req.id), seconds=round(made.seconds, 1))
    return "ready", a.id


def made_for(db: Session, version_id: uuid.UUID) -> dict[int, list[PictureOut]]:
    """The latest attempts per scene of a version, newest first."""
    from aimantra.assets.service import _names, outs

    rows = list(
        db.scalars(
            select(PictureRequest)
            .where(PictureRequest.version_id == version_id)
            .order_by(PictureRequest.created_at.desc())
        )
    )
    by_scene: dict[int, list[PictureRequest]] = defaultdict(list)
    for r in rows:
        if len(by_scene[r.scene_index]) < SHOWN:
            by_scene[r.scene_index].append(r)
    shown = [r for rs in by_scene.values() for r in rs]
    assets = list(db.scalars(select(Asset).where(Asset.id.in_([r.asset_id for r in shown if r.asset_id]))))
    asset_outs = {o.id: o for o in outs(db, assets)}
    names = _names(db, {r.requested_by for r in shown})
    return {
        scene: [
            PictureOut(
                id=r.id,
                status=r.status.value,
                error=r.error,
                seconds=r.seconds,
                created_at=r.created_at,
                requested_by_name=names.get(r.requested_by, ""),
                asset=asset_outs.get(r.asset_id) if r.asset_id else None,
            )
            for r in rs
        ]
        for scene, rs in by_scene.items()
    }


def running(db: Session, version_id: uuid.UUID) -> int:
    return len(
        list(
            db.scalars(
                select(PictureRequest.id).where(
                    PictureRequest.version_id == version_id, PictureRequest.status.in_(RUNNING)
                )
            )
        )
    )
