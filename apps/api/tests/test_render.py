"""F9 video render: what has to be ready first, the render job, reuse of a render with the same inputs,
a failed render and its retry, the quality checks and their reasons, the queue, and the file. A fake
renderer (FFmpeg writes a real small MP4) and fake voices; the renderer's own tests cover drawing and
byte-for-byte determinism."""

from __future__ import annotations

import subprocess
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from aimantra.audio import mixing
from aimantra.editorial.models import ContentItem
from aimantra.identity.models import AuditEvent, User
from aimantra.render import checks, service
from aimantra.render.models import Render
from fake_renderer import LAYOUT, FakeRenderer
from test_assets import _approved, jpeg, screen, upload
from test_audio import make as make_voice

Login = Callable[[User], TestClient]
MakeUser = Callable[..., User]

pytestmark = pytest.mark.skipif(mixing.ffmpeg_problem() is not None, reason="needs FFmpeg")


def _pictures(db: Session, c: TestClient, item: ContentItem, scenes: tuple[int, ...] = (2, 5)) -> list[str]:
    ids = []
    colours = ("navy", "olive", "teal", "maroon", "gray", "purple", "orange")
    for i in scenes:
        a = upload(c, jpeg(color=colours[i % 7]), name=f"p{i}.jpg").json()
        screen(db, a["id"])
        r = c.put(
            f"/api/videos/{item.id}/scenes/{i}/picture",
            json={"asset_id": a["id"], "crop": {"x": 0.5, "y": 0.4, "zoom": 1.2}},
        )
        assert r.status_code == 200, r.text
        ids.append(a["id"])
    return ids


def _render(db: Session, c: TestClient, item: ContentItem) -> dict[str, Any]:
    """Ask for a render and run its job, as the worker would."""
    r = c.post(f"/api/videos/{item.id}/render")
    assert r.status_code == 202, r.text
    body = r.json()
    if not body["reused"]:
        assert body["render"]["status"] == "queued"
        assert service.generate(db, uuid.UUID(body["render"]["id"])) in ("ready", "failed")
    return body  # type: ignore[no-any-return]


def _ready(db: Session, login: Login, make_user: MakeUser) -> tuple[ContentItem, dict[str, TestClient]]:
    item, c = _approved(db, login, make_user)
    e = c["editor"]
    _pictures(db, e, item)
    make_voice(db, e, item)
    return item, c


def test_a_render_waits_for_voice_and_pictures(db: Session, login: Login, make_user: MakeUser) -> None:
    item, c = _approved(db, login, make_user)
    e = c["editor"]
    v = e.get(f"/api/videos/{item.id}/video").json()
    assert not v["can_render"] and "voice-over" in v["why_not"]
    assert e.post(f"/api/videos/{item.id}/render").json()["code"] == "not_ready"
    make_voice(db, e, item)
    v = e.get(f"/api/videos/{item.id}/video").json()
    assert v["why_not"] == "Choose a picture for scenes 3 and 6 first (Pictures tab)."
    _pictures(db, e, item, (2,))
    assert "scene 6" in e.get(f"/api/videos/{item.id}/video").json()["why_not"]
    _pictures(db, e, item, (5,))
    v = e.get(f"/api/videos/{item.id}/video").json()
    assert v["can_render"] and v["why_not"] is None and v["setup_problem"] is None and v["render"] is None


def test_render_records_the_file_its_hash_time_and_checks(
    db: Session, login: Login, make_user: MakeUser, renderer: FakeRenderer, media: Path
) -> None:
    item, c = _ready(db, login, make_user)
    e = c["editor"]
    body = _render(db, e, item)
    assert body["reused"] is False
    v = e.get(f"/api/videos/{item.id}/video").json()
    r = v["render"]
    assert r["status"] == "ready" and r["has_file"] and r["render_ms"] == 1234 and r["concurrency"] == 8
    assert len(r["sha256"]) == 64 and r["renderer_version"] == "0.2.0+testbuild"
    keys = [k["key"] for k in r["checks"]]
    assert keys == [
        "resolution",
        "fps",
        "duration",
        "codec",
        "audio",
        "size",
        "black",
        "silence",
        "loudness",
        "safe_zone",
    ]
    by = {k["key"]: k for k in r["checks"]}
    for k in ("resolution", "fps", "codec", "audio", "size", "black", "safe_zone"):
        assert by[k]["ok"], by[k]
    # the fake voice-over is a few seconds long against a 60 s target: blocked, with the reason
    assert not by["duration"]["ok"] and by["duration"]["reason"].startswith("Too short")
    assert r["checks_ok"] is False
    # what was sent to the renderer: timings from the voice-over, pictures by storage key, channel style
    props = renderer.calls[0]["props"]
    assert [s["kind"] for s in props["scenes"]][2] in ("photo", "illustration")
    assert props["scenes"][2]["picture"]["crop"] == {"x": 0.5, "y": 0.4, "zoom": 1.2}
    assert props["scenes"][1]["start_ms"] > 0 and props["audio"].startswith("audio/tracks/")
    assert props["theme"]["caption_style"] in ("word_highlight", "bold_pop", "minimal")
    assert props["duration_ms"] > props["scenes"][-1]["end_ms"]
    # the file, to signed-in people only
    f = e.get(f"/api/renders/{r['id']}/file")
    assert f.status_code == 200 and f.headers["content-type"] == "video/mp4" and f.content[4:8] == b"ftyp"
    assert TestClient(e.app).get(f"/api/renders/{r['id']}/file").status_code == 401
    # the video stays in Production (approval is F10); the audit trail has the render
    db.refresh(item)
    assert item.status.value == "production"
    actions = set(db.scalars(select(AuditEvent.action)))
    assert {"render.requested", "render.ready"} <= actions


def test_the_same_inputs_reuse_the_render_and_a_change_makes_a_new_one(
    db: Session, login: Login, make_user: MakeUser, renderer: FakeRenderer
) -> None:
    item, c = _ready(db, login, make_user)
    e = c["editor"]
    first = _render(db, e, item)["render"]
    again = _render(db, e, item)
    assert again["reused"] is True and again["render"]["id"] == first["id"]
    assert len(renderer.calls) == 1 and db.query(Render).count() == 1
    # a different framing of one picture is a different video
    pic = e.get(f"/api/videos/{item.id}/visuals").json()["scenes"][2]["asset"]["id"]
    e.put(
        f"/api/videos/{item.id}/scenes/2/picture",
        json={"asset_id": pic, "crop": {"x": 0.2, "y": 0.4, "zoom": 1.2}},
    )
    assert e.get(f"/api/videos/{item.id}/video").json()["stale"] is True
    second = _render(db, e, item)
    assert second["reused"] is False and second["render"]["inputs_hash"] != first["inputs_hash"]
    # so is a different renderer build or render settings (S2: concurrency changes the bytes)
    renderer.build = "newbuild"
    third = _render(db, e, item)
    assert third["reused"] is False and third["render"]["inputs_hash"] != second["render"]["inputs_hash"]
    assert {r.number for r in db.scalars(select(Render))} == {1, 2, 3}


def test_a_failed_render_leaves_no_file_and_can_be_retried(
    db: Session, login: Login, make_user: MakeUser, renderer: FakeRenderer
) -> None:
    item, c = _ready(db, login, make_user)
    e = c["editor"]
    renderer.fail_with = "The renderer couldn't make the video: Chromium crashed"
    _render(db, e, item)
    r = e.get(f"/api/videos/{item.id}/video").json()["render"]
    assert r["status"] == "failed" and "Chromium crashed" in r["error"] and not r["has_file"]
    assert e.get(f"/api/renders/{r['id']}/file").status_code == 404
    renderer.fail_with = None
    again = _render(db, e, item)
    assert again["reused"] is False
    r2 = e.get(f"/api/videos/{item.id}/video").json()["render"]
    assert r2["status"] == "ready" and r2["number"] == 2 and r2["inputs_hash"] == r["inputs_hash"]


def test_one_render_at_a_time_with_a_queue_and_a_clear_setup_message(
    db: Session, login: Login, make_user: MakeUser, renderer: FakeRenderer
) -> None:
    item, c = _ready(db, login, make_user)
    e = c["editor"]
    renderer.down = True
    service.reset_cache()
    v = e.get(f"/api/videos/{item.id}/video").json()
    assert not v["can_render"] and "isn't running" in v["setup_problem"]
    r = e.post(f"/api/videos/{item.id}/render")
    assert r.status_code == 409 and r.json()["code"] == "setup"
    renderer.down = False
    service.reset_cache()
    queued = e.post(f"/api/videos/{item.id}/render").json()["render"]
    assert queued["queue_position"] == 1
    busy = e.post(f"/api/videos/{item.id}/render")
    assert busy.status_code == 409 and busy.json()["code"] == "busy"
    assert (
        e.get(f"/api/videos/{item.id}/video").json()["why_not"]
        == "A render of this video is already in progress."
    )
    card = next(x for x in e.get("/api/board").json() if x["id"] == str(item.id))
    assert card["progress"]["text"] == "Waiting to render (1st in line)…" and card["progress"]["busy"]


# --- the checks on their own ---------------------------------------------------------------------


def _video(
    tmp: Path,
    *,
    seconds: float,
    size: str = "1080x1920",
    colour: str = "0x3a5a80",
    audio: str | None = "sine",
) -> Path:
    out = tmp / "v.mp4"
    args = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={colour}:s={size}:r=30:d={seconds}"]
    if audio == "sine":  # a steady tone at about -14 LUFS
        args += [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
            "-af",
            "volume=7.8dB",
        ]
    elif audio == "silent":
        args += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={seconds}"]
    args += ["-c:v", "libx264", "-profile:v", "high", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
    if audio:
        args += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
    args += ["-movflags", "+faststart", str(out)]
    subprocess.run(args, check=True, capture_output=True)  # noqa: S603 - fixed program, test only
    return out


LAY = {"safe": LAYOUT["safe"], "boxes": LAYOUT["boxes"]}


def test_a_good_video_passes_every_check(tmp_path: Path) -> None:
    got = checks.run(_video(tmp_path, seconds=60), target_seconds=60, layout=LAY)
    assert all(c["ok"] for c in got), [c for c in got if not c["ok"]]
    assert {c["key"]: c["value"] for c in got}["duration"] == "60.0 s"


def test_every_failed_check_says_why(tmp_path: Path) -> None:
    got = {
        c["key"]: c
        for c in checks.run(
            _video(tmp_path, seconds=8, size="720x1280", colour="black", audio="silent"),
            target_seconds=60,
            layout={"safe": LAY["safe"], "boxes": {"captions": {"x": 0, "y": 1700, "w": 1080, "h": 200}}},
        )
    }
    expect = {
        "resolution": "isn't 1080 x 1920",
        "duration": "Too short",
        "black": "goes black at 0:00.0",
        "silence": "sound stops at 0:00.0",
        "loudness": "too quiet or too loud",
        "safe_zone": "under the apps' buttons",
    }
    for key, words in expect.items():
        assert not got[key]["ok"] and words in got[key]["reason"], got[key]
    assert got["safe_zone"]["value"] == "outside: captions"
    # no audio at all, and a layout the renderer didn't report, also fail rather than pass
    none = {
        c["key"]: c
        for c in checks.run(_video(tmp_path, seconds=60, audio=None), target_seconds=60, layout={})
    }
    assert not none["audio"]["ok"] and not none["safe_zone"]["ok"]
    assert "silence" not in none and "loudness" not in none
