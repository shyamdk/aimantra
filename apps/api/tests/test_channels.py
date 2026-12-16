"""F2: the channel profile (seed, read, edit, validation, stale saves) and feature flags."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aimantra.channels import service
from aimantra.channels.models import Channel
from aimantra.channels.schemas import ChannelProfile
from aimantra.core import flags
from aimantra.identity.models import AuditEvent, User

Login = Callable[[User], TestClient]
MakeUser = Callable[..., User]
SRC = Path(__file__).resolve().parents[1] / "src"


@pytest.fixture
def owner(login: Login, make_user: MakeUser) -> TestClient:
    return login(make_user("o@example.com", "owner"))


def editable(body: dict[str, Any]) -> dict[str, Any]:
    """The GET body turned into a PUT body."""
    return {k: v for k, v in body.items() if k not in ("id", "updated_at")}


# ---------------------------------------------------------------- seed


def test_seed_creates_one_draft_channel_and_never_overwrites(db: Session) -> None:
    assert db.scalar(select(func.count()).select_from(Channel)) == 1
    ch = service.get_channel(db)
    assert ch.status == "draft" and ch.version == 1
    seed = yaml.safe_load(service.SEED_FILE.read_text())
    assert ch.name == seed["name"]
    ch.name = "Edited"
    db.commit()
    assert service.seed_if_empty(db) is False
    assert service.get_channel(db).name == "Edited"


def test_seed_file_matches_the_schema() -> None:
    profile = ChannelProfile.model_validate(yaml.safe_load(service.SEED_FILE.read_text()))
    assert profile.pillars and profile.target_seconds


def test_no_channel_rules_are_hard_coded() -> None:
    """The channel's name and rules live in its profile (seeded from YAML), never in code."""
    seed = yaml.safe_load(service.SEED_FILE.read_text())
    needles = [seed["name"], *seed["pillars"], *seed["banned_topics"]]
    for path in SRC.rglob("*.py"):
        text = path.read_text()
        for needle in needles:
            assert needle not in text, f"{needle!r} is hard-coded in {path.relative_to(SRC)}"


def test_profile_reader_for_later_features(db: Session) -> None:
    p = service.get_profile(db)
    assert isinstance(p, ChannelProfile)
    assert p.style_defaults.colours.primary.startswith("#")


# ---------------------------------------------------------------- read and edit


def test_everyone_can_read_the_channel(login: Login, make_user: MakeUser) -> None:
    r = login(make_user("e@example.com", "editor")).get("/api/channel")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "draft" and body["version"] == 1
    assert body["style_defaults"]["visual_style"] in {
        "stick_figure",
        "photo_story",
        "illustrated",
        "kinetic_text",
    }


def test_owner_edits_saves_and_reloads(owner: TestClient, db: Session) -> None:
    body = editable(owner.get("/api/channel").json())
    body["tone"] = "Calm and precise."
    body["pillars"] = ["Space", " Oceans ", ""]
    body["style_defaults"]["colours"]["primary"] = "#ABCDEF"
    body["pronunciations"].append({"word": "Gaganyaan", "say": "guh-gun-yaan"})
    body["status"] = "active"
    r = owner.put("/api/channel", json=body)
    assert r.status_code == 200, r.text
    again = owner.get("/api/channel").json()
    assert again["version"] == 2 and again["status"] == "active"
    assert again["tone"] == "Calm and precise."
    assert again["pillars"] == ["Space", "Oceans"]  # trimmed, blanks dropped
    assert again["style_defaults"]["colours"]["primary"] == "#abcdef"
    assert {"word": "Gaganyaan", "say": "guh-gun-yaan"} in again["pronunciations"]
    ev = db.scalar(select(AuditEvent).where(AuditEvent.action == "channel.updated"))
    assert ev is not None
    assert set(ev.data["changes"]) == {"tone", "pillars", "style_defaults", "pronunciations", "status"}
    assert ev.data["changes"]["status"] == {"from": "draft", "to": "active"}


def test_saving_without_changes_keeps_the_version(owner: TestClient) -> None:
    body = editable(owner.get("/api/channel").json())
    assert owner.put("/api/channel", json=body).json()["version"] == 1


def test_a_stale_save_is_refused(owner: TestClient) -> None:
    first = editable(owner.get("/api/channel").json())
    second = copy.deepcopy(first)
    first["tone"] = "First save."
    assert owner.put("/api/channel", json=first).status_code == 200
    second["tone"] = "Second save, from an older copy."
    r = owner.put("/api/channel", json=second)
    assert r.status_code == 409
    assert "Reload" in r.json()["detail"]
    assert owner.get("/api/channel").json()["tone"] == "First save."


def test_only_the_owner_can_edit(login: Login, make_user: MakeUser) -> None:
    for role in ("editor", "reviewer"):
        c = login(make_user(f"{role}@example.com", role))
        body = editable(c.get("/api/channel").json())
        assert c.put("/api/channel", json=body).status_code == 403


@pytest.mark.parametrize(
    ("change", "field", "message"),
    [
        (lambda b: b.update(target_seconds=5), "target_seconds", "must be at least 15"),
        (lambda b: b.update(name="  "), "name", "can't be empty"),
        (lambda b: b.update(pillars=["", " "]), "pillars", "at least one content pillar"),
        (lambda b: b.update(pillars=["Space", "space"]), "pillars", "listed twice"),
        (lambda b: b["style_defaults"]["colours"].update(primary="yellow"), "style_defaults.colours.primary",
         "colour like #1a2b3c"),
        (lambda b: b["style_defaults"].update(visual_style="anime"), "style_defaults.visual_style",
         "must be one of: 'stick_figure'"),
        (lambda b: b["style_defaults"]["fonts"].update(heading="Comic Sans"), "style_defaults.fonts.heading",
         "Inter"),
        (lambda b: b.update(pronunciations=[{"word": "NASA", "say": "a"}, {"word": "nasa", "say": "b"}]),
         "pronunciations", "two pronunciations"),
        (lambda b: b.update(language="hi"), "language", "must be 'en'"),
        (lambda b: b.update(surprise=1), "surprise", "isn't a known field"),
    ],
)  # fmt: skip
def test_validation_errors_name_the_field(
    owner: TestClient, change: Callable[[dict[str, Any]], None], field: str, message: str
) -> None:
    body = editable(owner.get("/api/channel").json())
    change(body)
    r = owner.put("/api/channel", json=body)
    assert r.status_code == 422
    errors = r.json()["errors"]
    assert any(e["field"] == field and message in e["message"] for e in errors), errors
    assert r.json()["detail"].startswith(field)


def test_options_list_the_choices_with_labels(owner: TestClient) -> None:
    opts = owner.get("/api/channel/options").json()
    assert {o["value"] for o in opts["visual_style"]} == {
        "stick_figure",
        "photo_story",
        "illustrated",
        "kinetic_text",
    }
    assert {"value": "none", "label": "No music"} in opts["music_mood"]
    assert set(opts) == {"visual_style", "caption_style", "music_mood", "font", "status"}


# ---------------------------------------------------------------- feature flags


@pytest.fixture
def a_flag(db: Session, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setitem(flags.REGISTRY, "test.new_screen", "Shows the new screen")
    assert flags.sync(db) >= 1  # the test flag (the declared ones may be there already)
    db.commit()
    return "test.new_screen"


def test_flags_start_off_and_the_owner_toggles_them(
    a_flag: str, owner: TestClient, login: Login, make_user: MakeUser, db: Session
) -> None:
    assert flags.is_enabled(db, a_flag) is False
    listed = owner.get("/api/feature-flags").json()
    assert {"key": a_flag, "description": "Shows the new screen", "enabled": False, "notes": ""} in listed
    assert not any(f["enabled"] for f in listed)
    r = owner.patch(f"/api/feature-flags/{a_flag}", json={"enabled": True, "notes": "trying it"})
    assert r.json()["enabled"] is True and r.json()["notes"] == "trying it"
    db.expire_all()
    assert flags.is_enabled(db, a_flag) is True
    editor = login(make_user("e@example.com", "editor"))
    assert editor.get("/api/feature-flags").status_code == 200
    assert editor.patch(f"/api/feature-flags/{a_flag}", json={"enabled": False}).status_code == 403
    ev = db.scalar(select(AuditEvent).where(AuditEvent.action == "feature_flag.changed"))
    assert ev is not None and ev.subject_id == a_flag and ev.data == {"enabled": True, "notes": "trying it"}


def test_unknown_flags(owner: TestClient, db: Session) -> None:
    assert owner.patch("/api/feature-flags/nope", json={"enabled": True}).status_code == 404
    with pytest.raises(KeyError):
        flags.is_enabled(db, "nope")


def test_sync_adds_only_missing_flags(a_flag: str, db: Session) -> None:
    assert flags.sync(db) == 0
