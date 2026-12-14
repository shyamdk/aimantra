"""F7 asset library: upload checks, metadata stripping, provenance, the image safety screen, pictures
for scenes with framing, AI suggestions and images attached to a prompt. Fake AI and a temp folder."""

from __future__ import annotations

import io
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from aimantra.assets import service
from aimantra.assets.models import Asset
from aimantra.core.costs import CostEntry
from aimantra.core.storage import LocalStorage
from aimantra.identity.models import AuditEvent, User
from aimantra.safety.models import SafetyCheck
from fake_llm import FakeLLM, failing
from test_scripts import _drafted, _state

Login = Callable[[User], TestClient]
MakeUser = Callable[..., User]


def jpeg(
    w: int = 1200, h: int = 900, *, gps: bool = False, orientation: int | None = None, color: str = "navy"
) -> bytes:
    img = Image.new("RGB", (w, h), color)
    exif = Image.Exif()
    if gps:
        exif[0x8825] = {2: (12.0, 58.0, 0.0), 4: (77.0, 35.0, 0.0)}  # GPSInfo: latitude, longitude
        exif[0x010F] = "PhoneMaker"  # camera make
    if orientation:
        exif[0x0112] = orientation
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif.tobytes())
    return out.getvalue()


def png(w: int = 1000, h: int = 1000) -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", (w, h), (0, 0, 0, 0)).save(out, "PNG")
    return out.getvalue()


def upload(c: TestClient, data: bytes, name: str = "moon.jpg", **meta: str) -> Any:
    return c.post("/api/assets", files={"file": (name, data, "image/jpeg")}, data=meta)


def screen(db: Session, asset_id: str) -> str:
    return service.screen(db, uuid.UUID(asset_id))


@pytest.fixture
def team(login: Login, make_user: MakeUser) -> tuple[dict[str, TestClient], dict[str, User]]:
    users = {r: make_user(f"{r}@example.com", r) for r in ("owner", "editor", "reviewer")}
    return {r: login(u) for r, u in users.items()}, users


def test_upload_cleans_the_image_and_the_screen_describes_it(
    db: Session, llm: FakeLLM, team: Any, media: Path
) -> None:
    c, _ = team
    r = upload(c["editor"], jpeg(gps=True), tags="Moon, #moon, surface")
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["safety_status"] == "pending" and not a["usable"]  # not screened yet: can't be used
    assert a["origin"] == "own" and a["licence"] == "Own work" and a["provenance_ok"]
    assert a["tags"] == ["moon", "surface"] and (a["width"], a["height"]) == (1200, 900)
    row = db.get(Asset, uuid.UUID(a["id"]))
    assert row is not None
    stored = (media / row.path).read_bytes()
    assert Image.open(io.BytesIO(stored)).getexif() == {}  # GPS and camera are gone
    assert b"PhoneMaker" not in stored
    assert (media / str(row.thumb_path)).is_file()
    # the screen job: one image to the vision classifier, then pass with the AI's words added
    assert screen(db, a["id"]) == "pass"
    call = next(x for x in llm.calls if x.schema == "ImageVerdict")
    assert call.images == 1 and "moon.jpg" in call.user
    got = c["editor"].get(f"/api/assets/{a['id']}").json()
    assert got["usable"] and got["safety_status"] == "pass"
    assert got["description"].startswith("A grey cratered surface")
    assert got["tags"] == ["moon", "surface", "crater", "space"]
    assert db.scalars(select(CostEntry.task)).all() == ["image_screen"]
    assert db.scalars(select(SafetyCheck.subject_type)).all() == ["asset"]
    # files are served to signed-in people only, as images, never sniffed as something else
    f = c["reviewer"].get(f"/api/assets/{a['id']}/file")
    assert f.status_code == 200 and f.headers["content-type"] == "image/jpeg"
    assert f.headers["x-content-type-options"] == "nosniff"
    assert c["reviewer"].get(f"/api/assets/{a['id']}/thumb").status_code == 200
    events = db.scalars(select(AuditEvent.action).order_by(AuditEvent.created_at)).all()
    assert "asset.uploaded" in events and "asset.screened" in events


def test_uploads_are_checked_by_content_size_and_dimensions(
    team: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, _ = team
    e = c["editor"]
    assert upload(e, b"<svg onload=alert(1)>", "x.jpg").json()["code"] == "unsupported_type"
    gif = io.BytesIO()
    Image.new("RGB", (900, 900)).save(gif, "GIF")
    assert upload(e, gif.getvalue(), "anim.png").json()["code"] == "unsupported_type"
    assert upload(e, jpeg(800, 500)).json()["code"] == "too_small"
    # a PNG named .jpg is accepted as what it is; transparency is kept
    r = upload(e, png(), "logo.jpg")
    assert r.status_code == 201 and r.json()["mime"] == "image/png"
    first = upload(e, jpeg(color="teal"))
    assert first.status_code == 201
    dup = upload(e, jpeg(color="teal"), "again.jpg")
    assert dup.status_code == 409 and dup.json()["code"] == "duplicate"
    from aimantra.assets import images

    monkeypatch.setattr(images, "MAX_BYTES", 1000)
    assert upload(e, jpeg(color="olive")).status_code == 413
    # a phone photo taken sideways is turned upright
    monkeypatch.setattr(images, "MAX_BYTES", 20 * 1024 * 1024)
    turned = upload(e, jpeg(1200, 900, orientation=6, color="maroon")).json()
    assert (turned["width"], turned["height"]) == (900, 1200)


def test_an_asset_without_provenance_cant_be_used(db: Session, team: Any) -> None:
    c, _ = team
    r = upload(c["editor"], jpeg(), origin="licensed")
    a = r.json()
    screen(db, a["id"])
    got = c["editor"].get(f"/api/assets/{a['id']}").json()
    assert not got["provenance_ok"] and not got["usable"] and "licence" in got["provenance_problem"]
    pd = upload(c["editor"], jpeg(color="gray"), origin="public_domain").json()
    assert "link" in pd["provenance_problem"]
    body = {
        "origin": "licensed",
        "licence": "Unsplash licence",
        "credit": "Photo: A. Person",
        "tags": ["moon"],
    }
    fixed = c["editor"].put(f"/api/assets/{a['id']}", json=body).json()
    assert fixed["provenance_ok"] and fixed["usable"]
    ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "asset.updated")).one()
    assert ev.data["changes"]["licence"] == {"from": "", "to": "Unsplash licence"}
    assert c["editor"].get("/api/assets?usable=true").json()[0]["id"] == a["id"]


def test_the_image_screen_blocks_and_a_failed_screen_means_review(
    db: Session, llm: FakeLLM, team: Any
) -> None:
    from aimantra.safety.service import ImageVerdict

    c, users = team
    bad = upload(c["editor"], jpeg(color="red"), "gore.jpg").json()
    assert screen(db, bad["id"]) == "block"
    got = c["owner"].get(f"/api/assets/{bad['id']}").json()
    assert got["safety_status"] == "block" and not got["usable"]
    r = c["owner"].post(f"/api/assets/{bad['id']}/clear", json={"note": "fine"})
    assert r.status_code == 409  # a block can't be cleared
    # the classifier fails: never "pass"
    llm.on(ImageVerdict, failing("down"))
    odd = upload(c["editor"], jpeg(color="green")).json()
    assert screen(db, odd["id"]) == "review"
    got = c["editor"].get(f"/api/assets/{odd['id']}").json()
    assert got["safety_status"] == "review" and not got["usable"] and "couldn't run" in got["safety_reason"]
    # only an Owner or Reviewer can clear it, and must say what they checked
    assert c["editor"].post(f"/api/assets/{odd['id']}/clear", json={"note": "ok"}).status_code == 403
    assert c["reviewer"].post(f"/api/assets/{odd['id']}/clear", json={"note": " "}).status_code == 422
    ok = c["reviewer"].post(f"/api/assets/{odd['id']}/clear", json={"note": "Looked: a green test card."})
    assert ok.status_code == 200 and ok.json()["safety_status"] == "cleared" and ok.json()["usable"]
    assert (
        db.scalars(select(AuditEvent).where(AuditEvent.action == "asset.cleared")).one().actor_id
        == users["reviewer"].id
    )


def test_the_screen_can_be_routed_only_to_claude(monkeypatch: pytest.MonkeyPatch) -> None:
    from aimantra.providers import llm as llm_module

    real = llm_module._routes()
    cfg = {
        **real,
        "routes": {**real["routes"], "image_screen": {"provider": "ollama", "model": "x", "effort": "low"}},
    }
    monkeypatch.setattr(llm_module, "_routes", lambda: cfg)
    assert llm_module.route_for("image_screen")["provider"] == "claude"


def test_removing_and_restoring(db: Session, team: Any) -> None:
    c, _ = team
    a = upload(c["editor"], jpeg()).json()
    assert c["reviewer"].post(f"/api/assets/{a['id']}/remove").status_code == 403  # not theirs
    assert c["editor"].post(f"/api/assets/{a['id']}/remove").json()["removed"]
    assert c["editor"].get("/api/assets").json() == []
    assert [x["id"] for x in c["editor"].get("/api/assets?removed=true").json()] == [a["id"]]
    assert not c["owner"].post(f"/api/assets/{a['id']}/restore").json()["removed"]


def _approved(db: Session, login: Login, make_user: MakeUser) -> tuple[Any, dict[str, TestClient]]:
    item, c, _ = _drafted(db, login, make_user)
    v = _state(c["owner"], item)["latest"]
    r = c["reviewer"].post(f"/api/versions/{v['id']}/approve", json={"payload_hash": v["payload_hash"]})
    assert r.status_code == 200, r.text
    return item, c


def test_pictures_for_scenes_after_approval(db: Session, login: Login, make_user: MakeUser) -> None:
    item, c = _drafted(db, login, make_user)[:2]
    e = c["editor"]
    assert e.get(f"/api/videos/{item.id}/visuals").json() is None  # not approved yet
    a = upload(e, jpeg()).json()
    screen(db, a["id"])
    body = {"asset_id": a["id"], "crop": {"x": 0.3, "y": 0.6, "zoom": 1.5}}
    assert e.put(f"/api/videos/{item.id}/scenes/2/picture", json=body).json()["code"] == "not_editable"
    v = _state(c["owner"], item)["latest"]
    assert (
        c["reviewer"]
        .post(f"/api/versions/{v['id']}/approve", json={"payload_hash": v["payload_hash"]})
        .status_code
        == 200
    )
    vis = e.get(f"/api/videos/{item.id}/visuals").json()
    assert vis["editable"] and [s["scene_index"] for s in vis["scenes"] if s["needs_picture"]] == [2, 5]
    assert vis["scenes"][2]["hint"] == "a crater on the Moon"
    # a stick-figure scene doesn't take a picture; the framing is limited
    assert e.put(f"/api/videos/{item.id}/scenes/0/picture", json=body).json()["code"] == "no_picture"
    too = {"asset_id": a["id"], "crop": {"x": 0.3, "y": 0.6, "zoom": 5}}
    assert e.put(f"/api/videos/{item.id}/scenes/2/picture", json=too).status_code == 422
    r = e.put(f"/api/videos/{item.id}/scenes/2/picture", json=body)
    assert r.status_code == 200, r.text
    s2 = r.json()["scenes"][2]
    assert s2["asset"]["id"] == a["id"] and s2["crop"] == {"x": 0.3, "y": 0.6, "zoom": 1.5}
    assert e.get(f"/api/assets/{a['id']}").json()["used_in"] == 1
    # an unusable picture can't be chosen
    lic = upload(e, jpeg(color="gray"), origin="licensed").json()
    screen(db, lic["id"])
    bad = e.put(f"/api/videos/{item.id}/scenes/5/picture", json={"asset_id": lic["id"]})
    assert bad.status_code == 409 and bad.json()["code"] == "asset_unusable"
    pending = upload(e, jpeg(color="purple")).json()
    assert (
        e.put(f"/api/videos/{item.id}/scenes/5/picture", json={"asset_id": pending["id"]}).json()["code"]
        == "asset_unusable"
    )
    assert e.delete(f"/api/videos/{item.id}/scenes/2/picture").json()["scenes"][2]["asset"] is None
    acts = db.scalars(select(AuditEvent.action)).all()
    assert "scene.picture_set" in acts and "scene.picture_cleared" in acts


def test_ai_suggestions_come_with_reasons(
    db: Session, llm: FakeLLM, login: Login, make_user: MakeUser
) -> None:
    item, c = _approved(db, login, make_user)
    e = c["editor"]
    r = e.post(f"/api/videos/{item.id}/suggest-pictures")
    assert r.status_code == 409 and r.json()["code"] == "no_assets"
    ids = []
    for color in ("navy", "black"):
        a = upload(e, jpeg(color=color)).json()
        screen(db, a["id"])
        ids.append(a["id"])
    r = e.post(f"/api/videos/{item.id}/suggest-pictures")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["considered"] == 2
    assert [(s["scene_index"], s["fit"]) for s in out["suggestions"]] == [(2, 4), (5, 4)]  # a99 dropped
    assert all(s["reason"] and s["asset"]["id"] in ids for s in out["suggestions"])
    call = next(x for x in llm.calls if x.schema == "SuggestionsOut")
    assert call.images == 2 and "scene 3:" in call.user and "a crater on the Moon" in call.user
    assert "asset_suggest" in db.scalars(select(CostEntry.task)).all()


def test_a_prompt_can_attach_library_images(db: Session, team: Any) -> None:
    c, _ = team
    e = c["editor"]
    a = upload(e, jpeg()).json()
    r = e.post("/api/topic-prompts", json={"text": "How do craters form?", "asset_ids": [a["id"]]})
    assert r.status_code in (200, 201), r.text
    topics = e.get("/api/topics?view=prompts").json()
    assert topics[0]["prompt"]["asset_ids"] == [a["id"]]
    unknown = e.post("/api/topic-prompts", json={"text": "Craters again", "asset_ids": [str(uuid.uuid4())]})
    assert unknown.status_code == 422 and unknown.json()["code"] == "unknown_image"
    gore = upload(e, jpeg(color="red"), "gore.jpg").json()
    screen(db, gore["id"])
    blocked = e.post("/api/topic-prompts", json={"text": "Craters", "asset_ids": [gore["id"]]})
    assert blocked.json()["code"] == "blocked_image"


def test_storage_keys_cant_escape_the_media_folder(tmp_path: Path) -> None:
    s = LocalStorage(tmp_path)
    for key in ("../x", "/etc/passwd", "assets/../../x"):
        with pytest.raises(ValueError):
            s.put(key, b"x")
    s.put("assets/ok.jpg", b"x")
    assert s.get("assets/ok.jpg") == b"x" and not (tmp_path / "assets/ok.jpg.part").exists()
