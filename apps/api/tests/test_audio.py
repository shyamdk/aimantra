"""F8 voice and audio: per-scene voice with pronunciations, word timings, joining, loudness, music with
ducking, redoing one scene, costs, setup guidance and music uploads. Fake voices; real FFmpeg (a local
program, no network)."""

from __future__ import annotations

import io
import itertools
import uuid
import wave
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from aimantra.assets.models import Asset
from aimantra.audio import mixing, service
from aimantra.audio.models import AudioTrack
from aimantra.channels.models import Channel
from aimantra.core.costs import CostEntry
from aimantra.identity.models import AuditEvent, TeamSettings, User
from aimantra.providers import tts
from aimantra.providers.tts.elevenlabs import ElevenLabsProvider, words_from_characters
from aimantra.providers.tts.kokoro import word_times
from fake_tts import FakeTTS
from test_assets import _approved, jpeg, screen, upload
from test_scripts import _drafted

Login = Callable[[User], TestClient]
MakeUser = Callable[..., User]

pytestmark = pytest.mark.skipif(mixing.ffmpeg_problem() is not None, reason="needs FFmpeg")


def music_wav(seconds: float = 8.0, freq: float = 220.0) -> bytes:
    sr = 44_100
    t = np.arange(int(sr * seconds)) / sr
    tone = 0.2 * (np.sin(2 * np.pi * freq * t) + np.sin(2 * np.pi * freq * 1.5 * t))
    stereo = np.stack([tone, tone], axis=1)
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes((stereo * 32767).astype("<i2").tobytes())
    return out.getvalue()


def make(db: Session, c: TestClient, item: Any, **body: Any) -> dict[str, Any]:
    """Request a voice-over and run its job, as the worker would."""
    r = c.post(f"/api/videos/{item.id}/audio", json=body)
    assert r.status_code == 202, r.text
    t = r.json()
    assert t["status"] == "queued"
    service.generate(db, uuid.UUID(t["id"]))
    got = c.get(f"/api/videos/{item.id}/audio").json()
    assert got["track"]["id"] == t["id"]
    return got  # type: ignore[no-any-return]


# --- units ---------------------------------------------------------------------------------------


def test_pronunciations_change_what_is_said_not_what_is_shown() -> None:
    prons = [{"word": "ISS", "say": "I S S"}, {"word": "AI Mantra", "say": "A I Mantra"}]
    text, groups = service.spoken("Hello from the ISS, says ai mantra.", prons)
    assert text == "Hello from the I S S, says A I Mantra."
    assert groups == [
        (["Hello"], 1),
        (["from"], 1),
        (["the"], 1),
        (["ISS,"], 3),
        (["says"], 1),
        (["ai", "mantra."], 3),
    ]
    spoken_times = [tts.WordTime(w, i * 100, i * 100 + 80) for i, w in enumerate(text.split())]
    words = service.script_word_times(groups, spoken_times, offset_ms=1000, scene=2)
    assert [w["w"] for w in words] == ["Hello", "from", "the", "ISS,", "says", "ai", "mantra."]
    iss = words[3]
    assert (iss["s"], iss["e"], iss["scene"]) == (1300, 1580, 2)  # spans "I S S"
    ai, mantra = words[5], words[6]
    assert ai["s"] == 1700 and mantra["e"] == 1980 and ai["e"] == mantra["s"]  # "A I Mantra" shared


def test_kokoro_word_times_come_from_the_model_durations() -> None:
    # tokens: [pad, h, i, " ", t, h, e, r, e, pad]; durations in frames; 600 samples a frame
    durations = [5, 2, 3, 1, 2, 2, 2, 2, 2, 4]
    n_samples = sum(durations) * 600
    got = word_times(["hi", "there"], [(1, 3), (4, 9)], durations, n_samples, offset_samples=24_000)
    assert got == [
        tts.WordTime("hi", 1000 + 125, 1000 + 250),  # frames 5..10 at 25 ms a frame
        tts.WordTime("there", 1000 + 275, 1000 + 525),
    ]


def test_elevenlabs_returns_audio_timings_and_a_price_without_network() -> None:
    text = "Two words"
    alignment = {
        "characters": list(text),
        "character_start_times_seconds": [0.10, 0.15, 0.20, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55],
        "character_end_times_seconds": [0.15, 0.20, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.62],
    }
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        import base64

        return httpx.Response(
            200, json={"audio_base64": base64.b64encode(b"\x00\x01" * 2400).decode(), "alignment": alignment}
        )

    client = httpx.Client(base_url="https://api.elevenlabs.io", transport=httpx.MockTransport(handler))
    p = ElevenLabsProvider("sk_test", model="eleven_multilingual_v2", usd_per_1k_chars=0.30, client=client)
    s = p.synthesize(text, "voice123")
    assert [(w.word, w.start_ms, w.end_ms) for w in s.words] == [("Two", 100, 300), ("words", 350, 620)]
    assert s.usd == Decimal("0.002700") and s.duration_ms == 100
    req = seen[0]
    assert req.url.path == "/v1/text-to-speech/voice123/with-timestamps"
    assert req.url.params["output_format"] == "pcm_24000" and req.headers["xi-api-key"] == "sk_test"
    with pytest.raises(tts.TTSError):
        words_from_characters("three words here", alignment)
    assert ElevenLabsProvider("", model="m", usd_per_1k_chars=0.3).available() is not None


def test_loudness_is_normalised_to_the_target(tmp_path: Path) -> None:
    rng = np.random.default_rng(1)
    sr = 24_000
    quiet = np.concatenate([rng.normal(0, 0.02, sr // 2) if i % 2 else np.zeros(sr // 4) for i in range(16)])
    raw = tmp_path / "quiet.wav"
    mixing.write_wav(raw, (quiet * 32767).astype("<i2").tobytes(), sr)
    before = mixing.measure(raw)
    loud = mixing.normalise(["-i", str(raw)], tmp_path / "out.wav", lufs=-14, true_peak=-1.0, channels=1)
    assert before.lufs < -25
    assert abs(loud.lufs + 14) <= 1.0 and loud.true_peak <= -0.5
    assert service.loudness_ok(loud.lufs, loud.true_peak)
    assert not service.loudness_ok(-20.0, -3.0)


def test_ducking_curve_dips_while_speaking() -> None:
    words = [{"s": 1000, "e": 1500}, {"s": 1600, "e": 2000}, {"s": 5000, "e": 5400}]
    assert mixing.speech_segments(words) == [(1000, 2000), (5000, 5400)]
    g = mixing.duck_curve(8000, mixing.speech_segments(words), base_db=-20, duck_db=10, fade_ms=1000)
    db = 20 * np.log10(g[:6000])
    assert db[500] == pytest.approx(-20, abs=0.01)  # music alone
    assert db[1500] == pytest.approx(-30, abs=0.01)  # under the voice
    assert db[3500] == pytest.approx(-20, abs=0.01)  # back up between stretches
    assert g[-1] == 0.0  # faded out at the end


# --- the whole flow ------------------------------------------------------------------------------


def onsets_ms(wav_bytes: bytes) -> list[int]:
    """Where tones start in a WAV (energy in 5 ms windows crossing a threshold)."""
    with wave.open(io.BytesIO(wav_bytes)) as f:
        sr, ch = f.getframerate(), f.getnchannels()
        x = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(np.float64).reshape(-1, ch)[:, 0]
    win = sr // 200
    energy = np.sqrt(np.mean(x[: len(x) // win * win].reshape(-1, win) ** 2, axis=1))
    on = energy > energy.max() * 0.2
    return [i * 5 for i in range(1, len(on)) if on[i] and not on[i - 1]]


def test_voice_over_per_scene_with_timings_loudness_and_costs(
    db: Session, login: Login, make_user: MakeUser, voice: dict[str, FakeTTS], media: Path
) -> None:
    item, c = _approved(db, login, make_user)
    e = c["editor"]
    state = e.get(f"/api/videos/{item.id}/audio").json()
    assert state["editable"] and state["voice_id"] == "kokoro:af_heart" and not state["voice_paid"]
    assert state["setup_problem"] is None and state["track"] is None
    got = make(db, e, item)
    t = got["track"]
    assert t["status"] == "ready" and t["error"] is None and t["has_mix"] is False
    scenes = state["scenes"]
    assert len(voice["kokoro"].calls) == len([s for s in scenes if s["narration"].strip()])
    assert all(v == "af_heart" for _, v in voice["kokoro"].calls)
    assert t["loudness_ok"] and abs(t["lufs"] + 14) <= 1.0
    # every script word is timed, in order, scene by scene
    script_words = [w for s in scenes for w in s["narration"].split()]
    assert [w["w"] for w in t["words"]] == script_words
    assert all(a["e"] <= b["s"] for a, b in zip(t["words"], t["words"][1:], strict=False))
    # the timings match where the sound really is in the normalised file: within 100 ms
    row = db.get(AudioTrack, uuid.UUID(t["id"]))
    assert row is not None and row.path
    starts = onsets_ms((media / row.path).read_bytes())
    assert len(starts) == len(t["words"])
    assert max(abs(s - w["s"]) for s, w in zip(starts, t["words"], strict=True)) <= 100
    # scenes are back to back with the gap between them
    sc = t["scenes"]
    assert sc[0]["start_ms"] == 0 and all(
        b["start_ms"] - a["end_ms"] == 250 for a, b in itertools.pairwise(sc)
    )
    assert abs(t["duration_ms"] - sc[-1]["end_ms"]) <= 1
    # one ₹0 cost entry per clip, counted in characters, tied to the video and the person
    entries = db.scalars(select(CostEntry).where(CostEntry.task == "voice")).all()
    assert len(entries) == len(sc)
    assert all(x.unit_kind == "characters" and x.cost_inr == 0 and x.provider == "kokoro" for x in entries)
    assert {x.content_item_id for x in entries} == {item.id} and t["cost_inr"] == 0
    assert e.get(f"/api/audio/{t['id']}/voice").headers["content-type"] == "audio/wav"
    assert e.get(f"/api/audio/{t['id']}/mix").status_code == 404
    actions = db.scalars(select(AuditEvent.action).where(AuditEvent.action.like("audio.%"))).all()
    assert actions == ["audio.requested", "audio.ready"]


def test_the_length_target_is_the_scripts_like_the_render_check(
    db: Session, login: Login, make_user: MakeUser
) -> None:
    item, c = _approved(db, login, make_user)
    channel = db.scalars(select(Channel)).one()
    channel.target_seconds = 45  # the script asks for 60 s; the video is checked against that
    db.commit()
    assert c["editor"].get(f"/api/videos/{item.id}/audio").json()["target_seconds"] == 60


def test_redo_one_scene_keeps_the_others(
    db: Session, login: Login, make_user: MakeUser, voice: dict[str, FakeTTS]
) -> None:
    item, c = _approved(db, login, make_user)
    e = c["editor"]
    assert e.post(f"/api/videos/{item.id}/audio", json={"redo_scene": 1}).json()["code"] == "no_track"
    first = make(db, e, item)["track"]
    n_scenes = len(first["scenes"])
    voice["kokoro"].calls.clear()
    second = make(db, e, item, redo_scene=1)["track"]
    assert len(voice["kokoro"].calls) == 1  # only scene 2 was spoken again
    assert [s["new"] for s in second["scenes"]] == [i == 1 for i in range(n_scenes)]
    assert second["number"] == 2 and second["redo_scene"] == 1
    # asking again changes nothing that was said: every clip is reused, nothing is paid for
    voice["kokoro"].calls.clear()
    third = make(db, e, item)["track"]
    assert voice["kokoro"].calls == [] and not any(s["new"] for s in third["scenes"])
    history = e.get(f"/api/videos/{item.id}/audio").json()["history"]
    assert [h["number"] for h in history] == [3, 2, 1]
    assert len(db.scalars(select(CostEntry).where(CostEntry.task == "voice")).all()) == n_scenes + 1


def test_pronunciation_list_is_applied(
    db: Session, login: Login, make_user: MakeUser, voice: dict[str, FakeTTS]
) -> None:
    item, c = _approved(db, login, make_user)
    first_word = c["editor"].get(f"/api/videos/{item.id}/audio").json()["scenes"][0]["narration"].split()[0]
    ch = db.scalars(select(Channel)).one()
    ch.pronunciations = [{"word": first_word.strip(".,!?"), "say": "ZED ZED"}]
    db.commit()
    state = c["editor"].get(f"/api/videos/{item.id}/audio").json()
    assert state["scenes"][0]["spoken"].startswith("ZED ZED")
    t = make(db, c["editor"], item)["track"]
    assert voice["kokoro"].calls[0][0].startswith("ZED ZED")
    assert t["words"][0]["w"] == first_word  # captions keep the written word


def test_music_bed_is_mixed_under_the_voice(
    db: Session, login: Login, make_user: MakeUser, media: Path
) -> None:
    item, c = _approved(db, login, make_user)
    e = c["editor"]
    r = e.post("/api/assets", files={"file": ("bed.wav", music_wav(), "audio/wav")}, data={"origin": "own"})
    assert r.status_code == 201, r.text
    m = r.json()
    assert m["kind"] == "music" and m["mime"] == "audio/mp4" and 7900 <= m["duration_ms"] <= 8100
    assert m["safety_status"] == "review" and not m["usable"]  # a person listens first
    assert (
        e.post(f"/api/videos/{item.id}/audio", json={"music_asset_id": m["id"]}).json()["code"]
        == "asset_unusable"
    )
    assert e.post(f"/api/assets/{m['id']}/rescreen").status_code == 409  # no AI screen for music
    assert (
        c["reviewer"].post(f"/api/assets/{m['id']}/clear", json={"note": "listened, fine"}).json()["usable"]
    )
    # duplicate upload is recognised after cleaning
    assert e.post("/api/assets", files={"file": ("again.wav", music_wav(), "audio/wav")}).status_code == 409
    t = make(db, e, item, music_asset_id=m["id"])["track"]
    assert t["has_mix"] and t["music_name"] == "bed.wav" and t["loudness_ok"]
    assert abs(t["mix_lufs"] + 14) <= 1.0 and t["mix_true_peak"] <= -0.5
    row = db.get(AudioTrack, uuid.UUID(t["id"]))
    assert row is not None and row.mix_path
    with wave.open(str(media / row.mix_path)) as f:
        assert f.getnchannels() == 2 and f.getframerate() == 48_000
        mix_ms = f.getnframes() * 1000 // f.getframerate()
    assert mix_ms == pytest.approx(t["duration_ms"] + 1500, abs=30)  # music carries on, then fades
    assert e.get(f"/api/assets/{m['id']}").json()["used_in"] == 1
    # music never goes into a picture slot or a picture suggestion
    v = c["owner"].get(f"/api/videos/{item.id}/visuals").json()
    scene = next(s for s in v["scenes"] if s["needs_picture"])
    body = {"asset_id": m["id"], "crop": {"x": 0.5, "y": 0.5, "zoom": 1}}
    assert e.put(f"/api/videos/{item.id}/scenes/{scene['scene_index']}/picture", json=body).status_code == 422
    assert [a["id"] for a in e.get("/api/assets?kind=music").json()] == [m["id"]]
    assert e.get("/api/assets?kind=image").json() == []


def test_music_upload_checks(db: Session, login: Login, make_user: MakeUser) -> None:
    c = login(make_user("editor@example.com", "editor"))
    r = c.post("/api/assets", files={"file": ("x.mp3", b"not audio at all" * 100, "audio/mpeg")})
    assert r.status_code == 415 and "MP3" in r.json()["detail"]
    r = c.post("/api/assets", files={"file": ("short.wav", music_wav(seconds=2), "audio/wav")})
    assert r.status_code == 422 and "5 seconds" in r.json()["detail"]
    r = c.post(
        "/api/assets",
        files={"file": ("x.wav", music_wav(), "audio/wav")},
        data={"origin": "licensed"},
    )
    assert r.status_code == 201
    assert r.json()["provenance_problem"].startswith("A licensed music track needs the licence")
    # an image still goes the image way
    assert upload(c, jpeg()).json()["kind"] == "image"


def test_not_before_approval_or_outside_production(db: Session, login: Login, make_user: MakeUser) -> None:
    item, c = _drafted(db, login, make_user)[:2]
    assert c["editor"].get(f"/api/videos/{item.id}/audio").json() is None
    r = c["editor"].post(f"/api/videos/{item.id}/audio", json={})
    assert r.status_code == 409 and r.json()["code"] == "not_editable"


def test_one_at_a_time_and_failures_are_reported(
    db: Session, login: Login, make_user: MakeUser, voice: dict[str, FakeTTS]
) -> None:
    item, c = _approved(db, login, make_user)
    e = c["editor"]
    first = e.post(f"/api/videos/{item.id}/audio", json={}).json()
    r = e.post(f"/api/videos/{item.id}/audio", json={})
    assert r.status_code == 409 and r.json()["code"] == "busy"
    voice["kokoro"].fail_on = " "  # every scene fails
    assert service.generate(db, uuid.UUID(first["id"])) == "failed"
    t = e.get(f"/api/videos/{item.id}/audio").json()["track"]
    assert t["status"] == "failed" and t["error"] == "The fake voice failed."
    assert service.generate(db, uuid.UUID(first["id"])) == "skipped"  # a finished track isn't redone


def test_missing_setup_gives_clear_guidance(
    db: Session, login: Login, make_user: MakeUser, voice: dict[str, FakeTTS], monkeypatch: pytest.MonkeyPatch
) -> None:
    item, c = _approved(db, login, make_user)
    e = c["editor"]
    voice["kokoro"].problem = "The Kokoro voice model isn't installed. Run `make voice-models` once."
    assert "make voice-models" in e.get(f"/api/videos/{item.id}/audio").json()["setup_problem"]
    r = e.post(f"/api/videos/{item.id}/audio", json={})
    assert r.status_code == 409 and r.json()["code"] == "setup" and "make voice-models" in r.json()["detail"]
    voice["kokoro"].problem = None
    monkeypatch.setattr(mixing.shutil, "which", lambda _: None)
    problem = e.get(f"/api/videos/{item.id}/audio").json()["setup_problem"]
    assert "brew install ffmpeg" in problem
    with pytest.raises(mixing.MixError, match="brew install ffmpeg"):
        mixing.measure(Path("x.wav"))


def test_a_paid_voice_records_its_price_and_respects_the_cap(
    db: Session, login: Login, make_user: MakeUser, voice: dict[str, FakeTTS]
) -> None:
    item, c = _approved(db, login, make_user)
    ch = db.scalars(select(Channel)).one()
    ch.voice_id = "elevenlabs:voice123"
    db.commit()
    e = c["editor"]
    state = e.get(f"/api/videos/{item.id}/audio").json()
    assert state["voice_paid"] and state["voice_id"] == "elevenlabs:voice123"
    t = make(db, e, item)["track"]
    entries = db.scalars(select(CostEntry).where(CostEntry.task == "voice")).all()
    chars = sum(s["characters"] for s in t["scenes"])
    assert all(x.provider == "elevenlabs" and x.unit_kind == "characters" for x in entries)
    assert sum(x.units for x in entries) == chars
    assert sum(x.usd_amount for x in entries) == Decimal("0.0003") * chars
    assert t["cost_inr"] == pytest.approx(float(Decimal("0.0003") * chars * 90), abs=0.01)
    # cap reached: no paid voice
    settings = db.scalars(select(TeamSettings)).one()
    settings.monthly_cap_inr = 0
    db.commit()
    r = e.post(f"/api/videos/{item.id}/audio", json={"redo_scene": 0})
    assert r.status_code == 402 and r.json()["code"] == "budget"


def test_voices_lists_what_is_installed(db: Session, login: Login, make_user: MakeUser) -> None:
    c = login(make_user("editor@example.com", "editor"))
    ids = [v["id"] for v in c.get("/api/voices").json()]
    assert ids == ["kokoro:af_test", "elevenlabs:af_test"]


def test_music_asset_must_exist_and_be_music(db: Session, login: Login, make_user: MakeUser) -> None:
    item, c = _approved(db, login, make_user)
    e = c["editor"]
    pic = upload(e, jpeg()).json()
    screen(db, pic["id"])
    assert (
        e.post(f"/api/videos/{item.id}/audio", json={"music_asset_id": pic["id"]}).json()["code"]
        == "not_music"
    )
    assert (
        e.post(f"/api/videos/{item.id}/audio", json={"music_asset_id": str(uuid.uuid4())}).status_code == 404
    )
    assert db.scalars(select(Asset)).one().kind == "image"


def test_channel_voice_must_be_provider_and_voice() -> None:
    from pydantic import ValidationError

    from aimantra.channels.schemas import ChannelProfile

    base = {
        "name": "N",
        "niche": "n",
        "audience": "a",
        "tone": "t",
        "pillars": ["p"],
        "style_defaults": {},
        "target_seconds": 60,
    }
    with pytest.raises(ValidationError):
        ChannelProfile.model_validate({**base, "voice_id": "Rachel"})
    for ok in ("", "kokoro:af_heart", "elevenlabs:JBFqnCBsd6RMkjVDRZzb"):
        try:
            assert ChannelProfile.model_validate({**base, "voice_id": ok}).voice_id == ok
        except ValidationError as e:
            assert all(err["loc"][0] != "voice_id" for err in e.errors()), e


def test_empty_models_folder_setting_means_the_media_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    from aimantra.core.config import Settings

    monkeypatch.setenv("VOICE_MODELS_DIR", "")
    s = Settings()
    assert s.voice_models_dir == s.media_root / "models"
    monkeypatch.setenv("VOICE_MODELS_DIR", "/srv/voices")
    assert Settings().voice_models_dir == Path("/srv/voices").resolve()
