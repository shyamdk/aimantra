"""Make picture (F7, D34): illustrated scenes drawn by the (fake) local picture model, stored as generated
assets with provenance, screened like uploads, and used on a scene only when a person picks them."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from aimantra.assets import pictures
from aimantra.assets.models import Asset, PictureRequest
from aimantra.channels.service import get_channel
from aimantra.core import flags
from aimantra.core.costs import CostEntry
from aimantra.editorial.models import ContentItem
from aimantra.identity.models import AuditEvent, User
from fake_image import FakeImage
from test_assets import screen
from test_scripts import _drafted, _state

Login = Callable[[User], TestClient]
MakeUser = Callable[..., User]

HINT = "a giant panda with completely white fur, no black patches"


def _illustrated(payload: dict[str, Any]) -> dict[str, Any]:
    """Turn scene 4 (index 3) into an illustrated scene."""
    p = copy.deepcopy(payload)
    s = p["scenes"][3]
    s["style"] = "illustrated"
    s["visual"] = {
        **s["visual"],
        "kind": "illustration",
        "characters": [],
        "props": [],
        "background": None,
        "asset_hint": HINT,
        "motion": "slow_zoom_in",
        "emphasis": [],
    }
    return p


def _ready(
    db: Session, login: Login, make_user: MakeUser, *, flag: bool = True
) -> tuple[ContentItem, dict[str, TestClient]]:
    """An approved script with one illustrated scene (index 3) and one photo scene (index 2)."""
    item, c, _ = _drafted(db, login, make_user, by="owner")
    v1 = _state(c["editor"], item)["latest"]
    body = {"payload": _illustrated(v1["payload"]), "based_on_version_id": v1["id"]}
    r = c["editor"].post(f"/api/videos/{item.id}/versions", json=body)
    assert r.status_code == 201, r.text
    v2 = r.json()["version"]
    r = c["reviewer"].post(f"/api/versions/{v2['id']}/approve", json={"payload_hash": v2["payload_hash"]})
    assert r.status_code == 200, r.text
    flags.sync(db)
    db.commit()
    if flag:
        on = c["owner"].patch(f"/api/feature-flags/{pictures.FLAG}", json={"enabled": True})
        assert on.status_code == 200
    return item, c


def _make(c: TestClient, item: ContentItem, scene: int) -> Any:
    return c.post(f"/api/videos/{item.id}/scenes/{scene}/make-picture")


def test_make_a_picture_and_use_it(
    db: Session, login: Login, make_user: MakeUser, picture: FakeImage
) -> None:
    item, c = _ready(db, login, make_user)
    e = c["editor"]
    vis = e.get(f"/api/videos/{item.id}/visuals").json()
    assert vis["make"] == {"enabled": True, "problem": None, "style": pictures.DEFAULT_STYLE}
    assert [s["scene_index"] for s in vis["scenes"] if s["can_make"]] == [3]
    # only illustrated scenes are drawn: a photo scene needs a real photo
    assert _make(e, item, 2).json()["code"] == "not_illustration"
    r = _make(e, item, 3)
    assert r.status_code == 202, r.text
    made = r.json()["scenes"][3]["made"]
    assert [m["status"] for m in made] == ["queued"] and made[0]["requested_by_name"] == "editor@example.com"
    assert _make(e, item, 3).json()["code"] == "busy"  # one at a time per scene
    jobs = db.execute(text("SELECT task_name FROM procrastinate_jobs")).scalars().all()
    assert "assets.make_picture" in jobs
    board = next(x for x in e.get("/api/board").json() if x["id"] == str(item.id))
    assert board["progress"]["busy"] and board["progress"]["text"] == "Making 1 picture…"

    req = db.scalars(select(PictureRequest)).one()
    outcome, asset_id = pictures.generate(db, req.id)
    assert outcome == "ready" and asset_id is not None
    prompt, w, h, seed = picture.calls[0]
    assert prompt == f"{HINT}. Style: {pictures.DEFAULT_STYLE}" and (w, h) == (720, 1280) and seed == req.seed
    a = db.get(Asset, asset_id)
    assert a is not None and a.origin.value == "generated" and a.licence == "Fake, for tests"
    assert a.uploaded_by == req.requested_by and "ai-generated" in a.tags
    assert (a.width, a.height) == (720, 1280)
    cost = db.scalars(select(CostEntry).where(CostEntry.task == "picture")).one()
    assert cost.cost_inr == 0 and cost.units == 1 and cost.unit_kind == "images"
    assert cost.content_item_id == item.id
    acts = set(db.scalars(select(AuditEvent.action)))
    assert {"picture.requested", "picture.made"} <= acts

    # like an upload, it can't be used until the safety screen has passed
    s3 = e.get(f"/api/videos/{item.id}/visuals").json()["scenes"][3]
    shown = s3["made"][0]
    assert shown["status"] == "ready" and shown["asset"]["origin"] == "generated"
    assert not shown["asset"]["usable"]
    use = {"asset_id": str(asset_id)}
    assert e.put(f"/api/videos/{item.id}/scenes/3/picture", json=use).json()["code"] == "asset_unusable"
    assert screen(db, str(asset_id)) == "pass"
    r = e.put(f"/api/videos/{item.id}/scenes/3/picture", json=use)
    assert r.status_code == 200 and r.json()["scenes"][3]["asset"]["id"] == str(asset_id)
    # "Make another" is a new request with a new seed; the earlier one stays listed
    assert _make(e, item, 3).status_code == 202
    assert len(e.get(f"/api/videos/{item.id}/visuals").json()["scenes"][3]["made"]) == 2


def test_switched_off_or_not_running_is_explained(
    db: Session, login: Login, make_user: MakeUser, picture: FakeImage
) -> None:
    item, c = _ready(db, login, make_user, flag=False)
    e = c["editor"]
    assert e.get(f"/api/videos/{item.id}/visuals").json()["make"]["enabled"] is False
    r = _make(e, item, 3)
    assert r.status_code == 409 and r.json()["code"] == "flag_off" and "Feature flags" in r.json()["detail"]
    c["owner"].patch(f"/api/feature-flags/{pictures.FLAG}", json={"enabled": True})
    picture.problem_text = "The picture service isn't running. Start it: make image-server."
    assert e.get(f"/api/videos/{item.id}/visuals").json()["make"]["problem"] == picture.problem_text
    r = _make(e, item, 3)
    assert r.status_code == 409 and r.json()["code"] == "setup" and "make image-server" in r.json()["detail"]
    assert not db.scalars(select(PictureRequest)).all()


def test_a_failed_picture_is_shown_and_can_be_tried_again(
    db: Session, login: Login, make_user: MakeUser, picture: FakeImage
) -> None:
    item, c = _ready(db, login, make_user)
    e = c["editor"]
    assert _make(e, item, 3).status_code == 202
    picture.fail_with = "The picture model failed: out of memory"
    req = db.scalars(select(PictureRequest)).one()
    assert pictures.generate(db, req.id) == ("failed", None)
    made = e.get(f"/api/videos/{item.id}/visuals").json()["scenes"][3]["made"]
    assert made[0]["status"] == "failed" and "out of memory" in made[0]["error"]
    cost = db.scalars(select(CostEntry).where(CostEntry.task == "picture")).one()
    assert cost.ok is False and cost.cost_inr == 0
    assert "picture.failed" in set(db.scalars(select(AuditEvent.action)))
    picture.fail_with = None
    assert _make(e, item, 3).status_code == 202  # not busy any more


def test_the_channel_style_and_the_approval_gate(
    db: Session, login: Login, make_user: MakeUser, picture: FakeImage
) -> None:
    item, c, _ = _drafted(db, login, make_user)
    flags.sync(db)
    db.commit()
    c["owner"].patch(f"/api/feature-flags/{pictures.FLAG}", json={"enabled": True})
    # nothing is drawn before the script is approved
    assert _make(c["editor"], item, 3).json()["code"] == "not_editable"
    ch = get_channel(db)
    ch.style_defaults = {**ch.style_defaults, "illustrated_style_prompt": "soft watercolour, warm light"}
    db.commit()
    assert pictures.style(db) == "soft watercolour, warm light"
