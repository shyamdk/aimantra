"""Voice and audio (F8, docs/02 F8, docs/03 §9.3).

Once a script is approved and the video is in Production, anyone on the team can make its voice-over:
- each scene is spoken separately with the channel's voice, after the pronunciation list is applied,
  so one scene can be redone without redoing the rest;
- every word gets a start and end time (from the voice itself: D33) for the captions;
- the scenes are joined and the loudness normalised (-14 LUFS, -1 dBTP), then optionally laid over a
  music bed from the library that dips while someone speaks;
- every clip writes a cost entry (₹0 for the local voice), and each track records voice and cost.

Tracks are new rows per request; clips are shared between tracks when voice and words are the same."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aimantra.assets.models import Asset
from aimantra.audio import mixing
from aimantra.audio.models import AudioTrack, TrackStatus
from aimantra.audio.schemas import (
    AudioOut,
    AudioRequest,
    SceneLine,
    TrackBrief,
    TrackOut,
    TrackScene,
    VoiceOut,
    WordOut,
)
from aimantra.channels.service import get_channel
from aimantra.core import costs
from aimantra.core.config import get_settings
from aimantra.core.db import utcnow
from aimantra.core.errors import AppError
from aimantra.core.logging import get_logger
from aimantra.core.storage import storage
from aimantra.editorial.models import ContentItem, ContentVersion
from aimantra.identity.models import User
from aimantra.identity.service import record
from aimantra.providers import tts

log = get_logger(__name__)

EDITABLE_STAGES = ("production",)
BUSY = (TrackStatus.queued, TrackStatus.working)


# --- pronunciations ------------------------------------------------------------------------------


def _norm(w: str) -> str:
    return re.sub(r"[^\w]", "", w.lower())


def spoken(text: str, pronunciations: list[dict[str, str]]) -> tuple[str, list[tuple[list[str], int]]]:
    """Apply the pronunciation list. Returns the text to speak, and groups that map the script's words
    to the spoken words: [(script words, how many spoken words they became)], in order.

    An entry's `word` may be several words ("AI Mantra"); matching ignores case and punctuation, and
    the script's punctuation around the words is kept so the voice still pauses there."""
    entries = sorted(
        ((p["word"].split(), p["say"].split()) for p in pronunciations if p.get("word") and p.get("say")),
        key=lambda e: -len(e[0]),
    )
    words = text.split()
    out: list[str] = []
    groups: list[tuple[list[str], int]] = []
    i = 0
    while i < len(words):
        for match, say in entries:
            n = len(match)
            if [_norm(w) for w in words[i : i + n]] == [_norm(w) for w in match] and all(
                _norm(w) for w in match
            ):
                lead = re.match(r"^\W*", words[i])
                trail = re.search(r"\W*$", words[i + n - 1])
                said = list(say)
                said[0] = (lead.group(0) if lead else "") + said[0]
                said[-1] = said[-1] + (trail.group(0) if trail else "")
                out += said
                groups.append((words[i : i + n], len(said)))
                i += n
                break
        else:
            out.append(words[i])
            groups.append(([words[i]], 1))
            i += 1
    return " ".join(out), groups


def script_word_times(
    groups: list[tuple[list[str], int]], times: list[tts.WordTime], *, offset_ms: int, scene: int
) -> list[dict[str, Any]]:
    """Map the spoken words' times back to the script's words (captions show what was written)."""
    if sum(n for _, n in groups) != len(times):
        raise tts.TTSError("The voice's word timings don't match the text it was given.")
    out: list[dict[str, Any]] = []
    k = 0
    for script_words, n in groups:
        start, end = times[k].start_ms, times[k + n - 1].end_ms
        k += n
        step = (end - start) / len(script_words)
        for j, w in enumerate(script_words):  # several written words said as one: share the time
            out.append(
                {
                    "w": w,
                    "s": offset_ms + round(start + j * step),
                    "e": offset_ms + round(start + (j + 1) * step),
                    "scene": scene,
                }
            )
    return out


# --- reading -------------------------------------------------------------------------------------


def _approved_version(db: Session, item: ContentItem) -> ContentVersion | None:
    from aimantra.editorial.service import _approval, latest_version

    v = latest_version(db, item.id)
    if v is None:
        return None
    a = _approval(db, v)
    return v if a is not None and a.decision.value == "approved" else None


def _why_not_editable(db: Session, item: ContentItem) -> tuple[ContentVersion | None, str | None]:
    v = _approved_version(db, item)
    if v is None:
        return None, "The voice-over is made once the script is approved."
    if item.status.value not in EDITABLE_STAGES:
        return v, "The voice-over can be changed only while the video is in Production."
    return v, None


def channel_voice(db: Session) -> str:
    return get_channel(db).voice_id.strip() or tts.default_voice()


def voice_label(voice_id: str) -> str:
    provider, _, voice = voice_id.partition(":")
    if provider == "kokoro":
        return f"{voice} (Kokoro, free)"
    if provider == "elevenlabs":
        known = {v.id: v.name for v in _cached_voices()}
        return f"{known.get(voice_id, voice)} (ElevenLabs)"
    return voice_id


_voice_cache: list[tts.VoiceInfo] = []


def _cached_voices() -> list[tts.VoiceInfo]:
    if not _voice_cache:
        _voice_cache.extend(tts.voices())
    return _voice_cache


def voices() -> list[VoiceOut]:
    _voice_cache.clear()
    return [
        VoiceOut(id=v.id, name=v.name, accent=v.accent, gender=v.gender, paid=v.paid)
        for v in _cached_voices()
    ]


def setup_problem(voice_id: str) -> str | None:
    if (p := mixing.ffmpeg_problem()) is not None:
        return p
    try:
        provider, _ = tts.provider_for(voice_id)
    except tts.TTSError as e:
        return str(e)
    return provider.available()


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {u.id: u.name or u.email for u in db.scalars(select(User).where(User.id.in_(ids)))}


def _music_names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {a.id: a.filename or "music" for a in db.scalars(select(Asset).where(Asset.id.in_(ids)))}


def loudness_ok(lufs: float | None, tp: float | None) -> bool | None:
    if lufs is None or tp is None:
        return None
    a = tts.config()["audio"]
    return (
        abs(lufs - float(a["loudness_lufs"])) <= float(a["loudness_tolerance"])
        and tp <= float(a["true_peak_db"]) + 0.5
    )


def track_out(db: Session, t: AudioTrack) -> TrackOut:
    music = _music_names(db, {t.music_asset_id} if t.music_asset_id else set())
    names = _names(db, {t.created_by})
    ok = loudness_ok(t.lufs, t.true_peak)
    if ok and t.mix_path:
        ok = loudness_ok(t.mix_lufs, t.mix_true_peak)
    return TrackOut(
        id=t.id,
        number=t.number,
        version_id=t.version_id,
        status=t.status.value,
        provider=t.provider,
        voice_id=t.voice_id,
        voice_label=voice_label(t.voice_id),
        redo_scene=t.redo_scene,
        music_asset_id=t.music_asset_id,
        music_name=music.get(t.music_asset_id) if t.music_asset_id else None,
        duration_ms=t.duration_ms,
        lufs=t.lufs,
        true_peak=t.true_peak,
        mix_lufs=t.mix_lufs,
        mix_true_peak=t.mix_true_peak,
        loudness_ok=ok,
        has_mix=bool(t.mix_path),
        scenes=[
            TrackScene(
                index=s["index"],
                text=s["text"],
                spoken=s["spoken"],
                start_ms=s["start_ms"],
                end_ms=s["end_ms"],
                characters=s["characters"],
                new=s["new"],
            )
            for s in t.scenes
        ],
        words=[WordOut(**w) for w in t.word_timings],
        cost_inr=float(t.cost_inr),
        error=t.error,
        created_by=t.created_by,
        created_by_name=names.get(t.created_by, ""),
        created_at=t.created_at,
        finished_at=t.finished_at,
    )


def track_for(db: Session, track_id: uuid.UUID) -> AudioTrack:
    t = db.get(AudioTrack, track_id)
    if t is None:
        raise AppError(404, "not_found", "No such voice-over.")
    return t


def view(db: Session, item_id: uuid.UUID) -> AudioOut | None:
    from aimantra.editorial.service import item_for

    item = item_for(db, item_id)
    v, why = _why_not_editable(db, item)
    if v is None:
        return None
    voice_id = channel_voice(db)
    prons = get_channel(db).pronunciations
    tracks = list(
        db.scalars(select(AudioTrack).where(AudioTrack.item_id == item.id).order_by(AudioTrack.number.desc()))
    )
    current = next((t for t in tracks if t.version_id == v.id), None)
    vnums = (
        dict(
            db.execute(
                select(ContentVersion.id, ContentVersion.number).where(
                    ContentVersion.id.in_({t.version_id for t in tracks})
                )
            ).all()
        )
        if tracks
        else {}
    )
    names = _names(db, {t.created_by for t in tracks})
    music = _music_names(db, {t.music_asset_id for t in tracks if t.music_asset_id})
    a = tts.config()["audio"]
    provider_name = voice_id.partition(":")[0]
    return AudioOut(
        version_id=v.id,
        version_number=v.number,
        editable=why is None,
        why_not=why,
        voice_id=voice_id,
        voice_label=voice_label(voice_id),
        voice_paid=provider_name != "kokoro",
        setup_problem=setup_problem(voice_id),
        scenes=[
            SceneLine(index=s["index"], narration=s["narration"], spoken=spoken(s["narration"], prons)[0])
            for s in v.payload["scenes"]
        ],
        track=track_out(db, current) if current else None,
        history=[
            TrackBrief(
                id=t.id,
                number=t.number,
                version_number=vnums.get(t.version_id, 0),
                status=t.status.value,
                voice_label=voice_label(t.voice_id),
                redo_scene=t.redo_scene,
                music_name=music.get(t.music_asset_id) if t.music_asset_id else None,
                cost_inr=float(t.cost_inr),
                created_by_name=names.get(t.created_by, ""),
                created_at=t.created_at,
            )
            for t in tracks
        ],
        target_lufs=float(a["loudness_lufs"]),
        tolerance=float(a["loudness_tolerance"]),
        target_seconds=int(v.payload.get("target_seconds") or get_channel(db).target_seconds),
    )


# --- requesting ----------------------------------------------------------------------------------


def _music(db: Session, asset_id: uuid.UUID) -> Asset:
    from aimantra.assets.service import why_unusable

    a = db.get(Asset, asset_id)
    if a is None:
        raise AppError(404, "not_found", "No such music in the library.")
    if a.kind != "music":
        raise AppError(422, "not_music", "That library item isn't music.")
    if (problem := why_unusable(a)) is not None:
        raise AppError(409, "asset_unusable", problem)
    return a


def request(db: Session, *, actor: User, item_id: uuid.UUID, body: AudioRequest) -> AudioTrack:
    """Queue a new voice-over for the approved script. The caller commits, then queues the job."""
    from aimantra.editorial.service import item_for

    item = item_for(db, item_id)
    v, why = _why_not_editable(db, item)
    if v is None or why:
        raise AppError(409, "not_editable", why or "The voice-over is made once the script is approved.")
    busy = db.scalar(
        select(AudioTrack).where(AudioTrack.item_id == item.id, AudioTrack.status.in_(BUSY)).limit(1)
    )
    if busy is not None:
        raise AppError(409, "busy", "A voice-over for this video is already being made.")
    voice_id = channel_voice(db)
    if (problem := setup_problem(voice_id)) is not None:
        raise AppError(409, "setup", problem)
    indexes = {s["index"] for s in v.payload["scenes"]}
    if body.redo_scene is not None:
        if body.redo_scene not in indexes:
            raise AppError(404, "not_found", "No such scene.")
        prev = _last_ready(db, item.id, v.id)
        if prev is None:
            raise AppError(409, "no_track", "Make the whole voice-over first; then a scene can be redone.")
    if body.music_asset_id is not None:
        _music(db, body.music_asset_id)
    if voice_id.partition(":")[0] != "kokoro":
        costs.check_budget(db)
    number = (db.scalar(select(func.max(AudioTrack.number)).where(AudioTrack.item_id == item.id)) or 0) + 1
    t = AudioTrack(
        item_id=item.id,
        version_id=v.id,
        number=number,
        status=TrackStatus.queued,
        provider=voice_id.partition(":")[0],
        voice_id=voice_id,
        redo_scene=body.redo_scene,
        music_asset_id=body.music_asset_id,
        created_by=actor.id,
    )
    db.add(t)
    db.flush()
    record(
        db,
        "audio.requested",
        actor=actor,
        subject_type="content_item",
        subject_id=item.id,
        data={
            "video": item.working_title,
            "track": number,
            "voice": voice_id,
            "redo_scene": body.redo_scene + 1 if body.redo_scene is not None else None,
            "music": str(body.music_asset_id) if body.music_asset_id else None,
        },
    )
    return t


def _last_ready(db: Session, item_id: uuid.UUID, version_id: uuid.UUID | None = None) -> AudioTrack | None:
    stmt = select(AudioTrack).where(AudioTrack.item_id == item_id, AudioTrack.status == TrackStatus.ready)
    if version_id is not None:
        stmt = stmt.where(AudioTrack.version_id == version_id)
    return db.scalar(stmt.order_by(AudioTrack.number.desc()).limit(1))


# --- the job -------------------------------------------------------------------------------------


def clip_key(voice_id: str, text: str, take: str = "") -> str:
    h = hashlib.sha256(f"{voice_id}\n{text}\n{take}".encode()).hexdigest()
    return f"audio/clips/{h[:2]}/{h}"


def _load_clip(key: str) -> tuple[bytes, list[tts.WordTime]] | None:
    st = storage()
    if not (st.exists(f"{key}.wav") and st.exists(f"{key}.json")):
        return None
    pcm, rate = mixing.read_wav_pcm(st.get(f"{key}.wav"))
    if rate != tts.SAMPLE_RATE:
        return None
    words = [tts.WordTime(w["w"], w["s"], w["e"]) for w in json.loads(st.get(f"{key}.json"))]
    return pcm, words


def _save_clip(key: str, speech: tts.Speech) -> None:
    st = storage()
    st.put(
        f"{key}.json",
        json.dumps([{"w": w.word, "s": w.start_ms, "e": w.end_ms} for w in speech.words]).encode(),
    )
    st.put(f"{key}.wav", mixing.wav_bytes(speech.pcm, tts.SAMPLE_RATE))


def generate(db: Session, track_id: uuid.UUID) -> str:
    """The voice-over job. Never raises for an expected failure: the track says what went wrong."""
    t = db.get(AudioTrack, track_id, populate_existing=True)
    if t is None or t.status != TrackStatus.queued:
        return "skipped"
    t.status = TrackStatus.working
    db.commit()
    item = db.get(ContentItem, t.item_id)
    v = db.get(ContentVersion, t.version_id)
    assert item is not None and v is not None
    try:
        spent = _make(db, t, item, v)
    except (tts.TTSError, mixing.MixError, costs.BudgetExceeded) as e:
        db.rollback()
        t = db.get(AudioTrack, track_id, populate_existing=True)
        assert t is not None
        msg = str(e)
        return _finish_failed(db, t, item, msg)
    except Exception:
        db.rollback()
        log.exception("audio_failed", track=str(track_id))
        t = db.get(AudioTrack, track_id, populate_existing=True)
        assert t is not None
        return _finish_failed(db, t, item, "Something went wrong making the voice-over; try again.")
    t.status = TrackStatus.ready
    t.cost_inr = spent
    t.finished_at = utcnow()
    record(
        db,
        "audio.ready",
        actor=None,
        subject_type="content_item",
        subject_id=item.id,
        data={
            "video": item.working_title,
            "track": t.number,
            "seconds": round((t.duration_ms or 0) / 1000, 1),
            "lufs": t.lufs,
            "cost_inr": float(spent),
        },
    )
    from aimantra.editorial.service import notify

    notify(
        db,
        [t.created_by],
        kind="audio_ready",
        text=f"The voice-over for “{item.working_title}” is ready.",
        item=item,
    )
    db.commit()
    log.info("audio_ready", track=str(t.id), ms=t.duration_ms, lufs=t.lufs)
    return "ready"


def _finish_failed(db: Session, t: AudioTrack, item: ContentItem, msg: str) -> str:
    t.status = TrackStatus.failed
    t.error = msg[:1000]
    t.finished_at = utcnow()
    record(
        db,
        "audio.failed",
        actor=None,
        subject_type="content_item",
        subject_id=item.id,
        data={"video": item.working_title, "track": t.number, "error": t.error},
    )
    from aimantra.editorial.service import notify

    notify(
        db,
        [t.created_by],
        kind="audio_failed",
        text=f"The voice-over for “{item.working_title}” failed: {t.error}",
        item=item,
    )
    db.commit()
    log.warning("audio_failed", track=str(t.id), error=t.error)
    return "failed"


def _make(db: Session, t: AudioTrack, item: ContentItem, v: ContentVersion) -> Decimal:
    cfg = tts.config()["audio"]
    prons = get_channel(db).pronunciations
    prev = _last_ready(db, item.id)
    prev_clips = (
        {s["spoken"]: s["clip"] for s in prev.scenes if prev.voice_id == t.voice_id}
        if prev is not None
        else {}
    )
    spent = Decimal(0)
    clips: list[bytes] = []
    scene_rows: list[dict[str, Any]] = []
    timed: list[tuple[int, list[tuple[list[str], int]], list[tts.WordTime]]] = []
    for s in v.payload["scenes"]:
        text, groups = spoken(s["narration"], prons)
        if not text.strip():
            clips.append(b"")
            timed.append((s["index"], [], []))
            scene_rows.append(
                {
                    "index": s["index"],
                    "text": s["narration"],
                    "spoken": "",
                    "clip": None,
                    "characters": 0,
                    "new": False,
                }
            )
            continue
        redo = t.redo_scene == s["index"]
        key = clip_key(t.voice_id, text, take=str(t.id) if redo else "")
        if not redo and text in prev_clips and prev_clips[text]:
            key = prev_clips[text]  # keep an earlier take of these exact words
        cached = None if redo else _load_clip(key)
        new = cached is None
        if cached is None:
            speech = tts.speak(
                db,
                text=text,
                voice_id=t.voice_id,
                user_id=t.created_by,
                content_item_id=item.id,
                subject_type="audio_track",
                subject_id=t.id,
            )
            spent += (speech.usd * Decimal(str(get_settings().usd_inr_rate))).quantize(Decimal("0.0001"))
            _save_clip(key, speech)
            db.commit()  # the cost entry stays even if a later step fails
            pcm, words = speech.pcm, speech.words
        else:
            pcm, words = cached
        clips.append(pcm)
        timed.append((s["index"], groups, words))
        scene_rows.append(
            {
                "index": s["index"],
                "text": s["narration"],
                "spoken": text,
                "clip": key,
                "characters": len(text),
                "new": new,
            }
        )
    if not any(clips):
        raise tts.TTSError("The script has no narration to speak.")
    joined, starts = mixing.join(clips, tts.SAMPLE_RATE, int(cfg["scene_gap_ms"]))
    word_timings: list[dict[str, Any]] = []
    for (index, groups, words), start, row, pcm in zip(timed, starts, scene_rows, clips, strict=True):
        row["start_ms"] = start
        row["end_ms"] = start + len(pcm) // 2 * 1000 // tts.SAMPLE_RATE
        if groups:
            word_timings += script_word_times(groups, words, offset_ms=start, scene=index)
    duration_ms = len(joined) // 2 * 1000 // tts.SAMPLE_RATE
    st = storage()
    base = f"audio/tracks/{t.item_id}/{t.number}"
    with tempfile.TemporaryDirectory() as d:
        raw = Path(d) / "voice_raw.wav"
        mixing.write_wav(raw, joined, tts.SAMPLE_RATE)
        voice_out = Path(d) / "voice.wav"
        loud = mixing.normalise(
            ["-i", str(raw)],
            voice_out,
            lufs=float(cfg["loudness_lufs"]),
            true_peak=float(cfg["true_peak_db"]),
            channels=1,
        )
        st.put(f"{base}/voice.wav", voice_out.read_bytes())
        t.path, t.lufs, t.true_peak = f"{base}/voice.wav", loud.lufs, loud.true_peak
        if t.music_asset_id is not None:
            music = _music(db, t.music_asset_id)
            mix_out = Path(d) / "mix.wav"
            ml = mixing.mix(
                voice_out,
                st.local_path(music.path),
                mix_out,
                words=word_timings,
                voice_ms=duration_ms,
                tail_ms=int(cfg["music_tail_ms"]),
                base_db=float(cfg["music_db"]),
                duck_db=float(cfg["duck_db"]),
                lufs=float(cfg["loudness_lufs"]),
                true_peak=float(cfg["true_peak_db"]),
            )
            st.put(f"{base}/mix.wav", mix_out.read_bytes())
            t.mix_path, t.mix_lufs, t.mix_true_peak = f"{base}/mix.wav", ml.lufs, ml.true_peak
    t.duration_ms = duration_ms
    t.word_timings = word_timings
    t.scenes = scene_rows
    return spent
