"""Video render (F9, docs/02 F9, docs/03 §9.2-9.4).

Once the script is approved, every picture scene has a usable picture and the voice-over for that
version is ready, anyone on the team can render the video while it is in Production:
- the props (storyboard, timings, pictures, voice-over, channel style) and the inputs hash are worked
  out; a finished render with the same hash is reused instead of made again (same inputs, same video);
- otherwise a render is queued; one renders at a time (the lock), and the board shows the queue;
- the job asks the renderer for the MP4, records its sha256 and time, and runs the quality checks;
- a failed render leaves no file and can simply be asked for again.
The video stays in Production: sending it for approval is F10."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aimantra.assets.models import Asset, SceneAsset
from aimantra.audio import mixing
from aimantra.audio.models import AudioTrack, TrackStatus
from aimantra.channels.service import get_channel
from aimantra.core.db import utcnow
from aimantra.core.errors import AppError
from aimantra.core.logging import get_logger
from aimantra.core.storage import storage
from aimantra.editorial.models import ContentItem, ContentVersion
from aimantra.identity.models import User
from aimantra.identity.service import record
from aimantra.render import checks, client
from aimantra.render.models import BUSY, Render, RenderStatus
from aimantra.render.props import build
from aimantra.render.schemas import CheckOut, RenderBrief, RenderOut, VideoOut

log = get_logger(__name__)

EDITABLE_STAGES = ("production",)
PICTURE_KINDS = ("photo", "illustration")
_INFO_TTL_S = 15.0
_info_cache: tuple[float, client.Info | None, str | None] | None = None


def renderer_info(*, fresh: bool = False) -> tuple[client.Info | None, str | None]:
    """The renderer's version and settings, or why it can't be reached (cached briefly for polling)."""
    global _info_cache
    now = time.monotonic()
    if not fresh and _info_cache is not None and now - _info_cache[0] < _INFO_TTL_S:
        return _info_cache[1], _info_cache[2]
    try:
        info, problem = client.renderer().info(), None
    except client.RendererError as e:
        info, problem = None, str(e)
    _info_cache = (now, info, problem)
    return info, problem


def reset_cache() -> None:
    global _info_cache
    _info_cache = None


# --- what is needed first ------------------------------------------------------------------------


def _approved_version(db: Session, item: ContentItem) -> ContentVersion | None:
    from aimantra.editorial.service import _approval, latest_version

    v = latest_version(db, item.id)
    if v is None:
        return None
    a = _approval(db, v)
    return v if a is not None and a.decision.value == "approved" else None


def _latest_track(db: Session, v: ContentVersion) -> AudioTrack | None:
    return db.scalar(
        select(AudioTrack).where(AudioTrack.version_id == v.id).order_by(AudioTrack.number.desc()).limit(1)
    )


def _scene_list(indexes: list[int]) -> str:
    n = [str(i + 1) for i in indexes]
    return ("scene " if len(n) == 1 else "scenes ") + (
        ", ".join(n[:-1]) + " and " + n[-1] if len(n) > 1 else n[0]
    )


def blockers(db: Session, item: ContentItem, v: ContentVersion) -> tuple[AudioTrack | None, str | None]:
    """The voice-over to render with, and what has to happen before a render can start (or None)."""
    from aimantra.assets.service import why_unusable

    if item.status.value not in EDITABLE_STAGES:
        return None, "The video can be rendered only while it is in Production."
    track = _latest_track(db, v)
    if track is None:
        return None, "Make the voice-over first (Voice tab): the video is timed by it."
    if track.status in (TrackStatus.queued, TrackStatus.working):
        return None, "The voice-over is still being made."
    if track.status == TrackStatus.failed:
        return None, "The last voice-over failed: make it again (Voice tab)."
    need = [s["index"] for s in v.payload["scenes"] if s["visual"]["kind"] in PICTURE_KINDS]
    rows = {r.scene_index: r for r in db.scalars(select(SceneAsset).where(SceneAsset.version_id == v.id))}
    missing = [i for i in need if i not in rows]
    if missing:
        return track, f"Choose a picture for {_scene_list(missing)} first (Pictures tab)."
    assets = {
        a.id: a for a in db.scalars(select(Asset).where(Asset.id.in_([r.asset_id for r in rows.values()])))
    }
    bad = [i for i in need if why_unusable(assets[rows[i].asset_id]) is not None]
    if bad:
        why = why_unusable(assets[rows[bad[0]].asset_id])
        return track, f"The picture for {_scene_list(bad)} can't be used: {why}"
    return track, None


# --- reading -------------------------------------------------------------------------------------


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {u.id: u.name or u.email for u in db.scalars(select(User).where(User.id.in_(ids)))}


def queue_position(db: Session, r: Render) -> int | None:
    if r.status != RenderStatus.queued:
        return None
    ahead = db.scalar(
        select(func.count())
        .select_from(Render)
        .where(Render.status.in_(BUSY), Render.created_at < r.created_at)
    )
    return int(ahead or 0) + 1


def render_out(db: Session, r: Render) -> RenderOut:
    v = db.get(ContentVersion, r.version_id)
    return RenderOut(
        id=r.id,
        number=r.number,
        version_id=r.version_id,
        version_number=v.number if v else 0,
        status=r.status.value,
        queue_position=queue_position(db, r),
        inputs_hash=r.inputs_hash,
        renderer_version=r.renderer_version,
        concurrency=r.settings.get("concurrency"),
        sha256=r.sha256,
        bytes=r.bytes,
        duration_ms=r.duration_ms,
        render_ms=r.render_ms,
        checks=[CheckOut(**c) for c in r.checks],
        checks_ok=r.checks_ok,
        error=r.error,
        has_file=bool(r.path and r.status == RenderStatus.ready),
        created_by_name=_names(db, {r.created_by}).get(r.created_by, ""),
        created_at=r.created_at,
        started_at=r.started_at,
        finished_at=r.finished_at,
    )


def _stale(db: Session, r: Render, track: AudioTrack | None) -> bool:
    """Did anything the render was made from change since? (A cheap look; the hash decides for real.)"""
    if track is None or track.id != r.audio_track_id:
        return True
    changed = db.scalar(select(func.max(SceneAsset.updated_at)).where(SceneAsset.version_id == r.version_id))
    if changed is not None and changed > r.created_at:
        return True
    return get_channel(db).updated_at > r.created_at


def view(db: Session, item_id: uuid.UUID) -> VideoOut | None:
    from aimantra.editorial.service import item_for

    item = item_for(db, item_id)
    v = _approved_version(db, item)
    if v is None:
        return None
    track, why = blockers(db, item, v)
    renders = list(db.scalars(select(Render).where(Render.item_id == item.id).order_by(Render.number.desc())))
    current = next((r for r in renders if r.version_id == v.id), None)
    busy = any(r.status in BUSY for r in renders)
    if why is None and busy:
        why = "A render of this video is already in progress."
    _, problem = renderer_info()
    vnums = dict(
        db.execute(
            select(ContentVersion.id, ContentVersion.number).where(
                ContentVersion.id.in_({r.version_id for r in renders} or {v.id})
            )
        ).all()
    )
    names = _names(db, {r.created_by for r in renders})
    return VideoOut(
        version_id=v.id,
        version_number=v.number,
        can_render=why is None and problem is None,
        why_not=why,
        setup_problem=problem,
        target_seconds=int(v.payload.get("target_seconds") or get_channel(db).target_seconds),
        render=render_out(db, current) if current else None,
        stale=bool(current and current.status == RenderStatus.ready and _stale(db, current, track)),
        history=[
            RenderBrief(
                id=r.id,
                number=r.number,
                version_number=vnums.get(r.version_id, 0),
                status=r.status.value,
                checks_ok=r.checks_ok,
                render_ms=r.render_ms,
                created_by_name=names.get(r.created_by, ""),
                created_at=r.created_at,
            )
            for r in renders
        ],
    )


def render_for(db: Session, render_id: uuid.UUID) -> Render:
    r = db.get(Render, render_id)
    if r is None:
        raise AppError(404, "not_found", "No such render.")
    return r


# --- requesting ----------------------------------------------------------------------------------


def request(db: Session, *, actor: User, item_id: uuid.UUID) -> tuple[Render, bool]:
    """Queue a render of the approved script, or return the finished render made from the very same
    inputs (reused = True). The caller commits, then queues the job when a new render was made."""
    from aimantra.editorial.service import item_for

    item = item_for(db, item_id)
    v = _approved_version(db, item)
    if v is None:
        raise AppError(409, "not_editable", "The video is rendered once the script is approved.")
    track, why = blockers(db, item, v)
    if why is not None or track is None:
        raise AppError(409, "not_ready", why or "The voice-over isn't ready.")
    busy = db.scalar(select(Render).where(Render.item_id == item.id, Render.status.in_(BUSY)).limit(1))
    if busy is not None:
        raise AppError(409, "busy", "A render of this video is already in progress.")
    info, problem = renderer_info(fresh=True)
    if info is None:
        raise AppError(409, "setup", problem or client.START_HINT)
    inputs = build(db, version=v, track=track, channel=get_channel(db))
    digest = inputs.hash(info)
    same = db.scalar(
        select(Render)
        .where(Render.item_id == item.id, Render.inputs_hash == digest, Render.status == RenderStatus.ready)
        .order_by(Render.number.desc())
        .limit(1)
    )
    if same is not None and same.path and storage().exists(same.path):
        record(
            db,
            "render.reused",
            actor=actor,
            subject_type="content_item",
            subject_id=item.id,
            data={"video": item.working_title, "render": same.number, "inputs_hash": digest},
        )
        return same, True
    number = (db.scalar(select(func.max(Render.number)).where(Render.item_id == item.id)) or 0) + 1
    base = f"renders/{item.id}/{number}"
    storage().put(f"{base}/props.json", _canonical(inputs.props))
    r = Render(
        item_id=item.id,
        version_id=v.id,
        audio_track_id=track.id,
        number=number,
        status=RenderStatus.queued,
        inputs_hash=digest,
        renderer_version=info.label,
        settings=info.settings,
        props_path=f"{base}/props.json",
        created_by=actor.id,
    )
    db.add(r)
    db.flush()
    record(
        db,
        "render.requested",
        actor=actor,
        subject_type="content_item",
        subject_id=item.id,
        data={"video": item.working_title, "render": number, "version": v.number, "inputs_hash": digest},
    )
    return r, False


def _canonical(doc: dict[str, Any]) -> bytes:
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


# --- the job -------------------------------------------------------------------------------------


def generate(db: Session, render_id: uuid.UUID) -> str:
    """The render job. Never raises for an expected failure: the render says what went wrong."""
    r = db.get(Render, render_id, populate_existing=True)
    if r is None or r.status != RenderStatus.queued:
        return "skipped"
    item = db.get(ContentItem, r.item_id)
    v = db.get(ContentVersion, r.version_id)
    assert item is not None and v is not None
    r.status = RenderStatus.rendering
    r.started_at = utcnow()
    db.commit()
    output = f"renders/{r.item_id}/{r.number}/video.mp4"
    try:
        props = json.loads(storage().get(r.props_path))
        info = client.renderer().info()
        if info.label != r.renderer_version or info.settings != r.settings:
            # the renderer changed since the request: the hash must describe what is actually drawn
            from aimantra.render.props import inputs_hash

            track = db.get(AudioTrack, r.audio_track_id)
            assert track is not None
            media = build(db, version=v, track=track, channel=get_channel(db)).media
            r.inputs_hash = inputs_hash(props, media, info)
            r.renderer_version, r.settings = info.label, info.settings
        result = client.renderer().render(output=output, props=props)
        r.status = RenderStatus.checking
        r.render_ms = result.ms
        db.commit()
        path = storage().local_path(output)
        if not path.exists():
            raise client.RendererError("The renderer said it finished, but the video file isn't there.")
        r.path = output
        r.bytes = path.stat().st_size
        r.sha256 = _sha256(path)
        target = int(v.payload.get("target_seconds") or get_channel(db).target_seconds)
        r.checks = checks.run(path, target_seconds=target, layout=result.layout)
        r.duration_ms = round(float(mixing.ffprobe(path).get("format", {}).get("duration") or 0) * 1000)
        r.checks_ok = all(c["ok"] for c in r.checks)
    except (client.RendererError, mixing.MixError) as e:
        db.rollback()
        return _finish_failed(db, render_id, item, str(e))
    except Exception:
        db.rollback()
        log.exception("render_failed", render=str(render_id))
        return _finish_failed(db, render_id, item, "Something went wrong making the video; try again.")
    r.status = RenderStatus.ready
    r.finished_at = utcnow()
    failed = [c["label"] for c in r.checks if not c["ok"]]
    record(
        db,
        "render.ready",
        actor=None,
        subject_type="content_item",
        subject_id=item.id,
        data={
            "video": item.working_title,
            "render": r.number,
            "seconds": round((r.duration_ms or 0) / 1000, 1),
            "render_seconds": round((r.render_ms or 0) / 1000, 1),
            "sha256": r.sha256,
            "checks_failed": failed,
        },
    )
    from aimantra.editorial.service import notify

    text = (
        f"The video for “{item.working_title}” is ready and passed its checks."
        if not failed
        else f"The video for “{item.working_title}” is ready, but failed: {', '.join(failed)}."
    )
    notify(db, [r.created_by], kind="render_ready", text=text, item=item)
    db.commit()
    log.info("render_ready", render=str(r.id), ms=r.render_ms, checks_ok=r.checks_ok)
    return "ready"


def _sha256(path: Any) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _finish_failed(db: Session, render_id: uuid.UUID, item: ContentItem, msg: str) -> str:
    r = db.get(Render, render_id, populate_existing=True)
    assert r is not None
    r.status = RenderStatus.failed
    r.error = msg[:1000]
    r.path = None
    r.finished_at = utcnow()
    record(
        db,
        "render.failed",
        actor=None,
        subject_type="content_item",
        subject_id=item.id,
        data={"video": item.working_title, "render": r.number, "error": r.error},
    )
    from aimantra.editorial.service import notify

    notify(
        db,
        [r.created_by],
        kind="render_failed",
        text=f"The video for “{item.working_title}” couldn't be rendered: {r.error}",
        item=item,
    )
    db.commit()
    log.warning("render_failed", render=str(r.id), error=r.error)
    return "failed"
