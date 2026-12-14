"""F6 script and storyboard: the AI draft after research, versions, the approval gate and its rule,
stale saves, rewriting a scene, comments, assignment, notifications and the board. Fake AI only."""

from __future__ import annotations

import copy
import uuid
from collections.abc import Callable
from typing import Any

import pytest
import sqlalchemy.exc
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from aimantra.core.costs import CostEntry
from aimantra.editorial import service
from aimantra.editorial.models import ContentItem, ContentVersion, Notification
from aimantra.identity.models import AuditEvent, User
from aimantra.research import service as research
from aimantra.research.models import ResearchPack
from aimantra.safety.service import CategoryScores, SafetyVerdict
from fake_llm import FakeLLM, failing
from test_research import _web_for
from test_topics import add_story

Login = Callable[[User], TestClient]
MakeUser = Callable[..., User]


def then_draft(db: Session, pack_id: uuid.UUID) -> bool:
    from aimantra.research import jobs  # late: the worker module reads the database URL on import

    return jobs.then_draft(db, pack_id)


def _drafted(
    db: Session, login: Login, make_user: MakeUser, *, by: str = "owner"
) -> tuple[ContentItem, dict[str, TestClient], dict[str, User]]:
    """A video started by `by`, researched, and drafted by the (fake) AI: version 1 in Script review."""
    users = {r: make_user(f"{r}@example.com", r) for r in ("owner", "editor", "reviewer")}
    clients = {r: login(u) for r, u in users.items()}
    story = add_story(db, "NASA moon rover finds ice", tiers=(1, 2))
    assert clients[by].post(f"/api/topics/{story.id}/generate").status_code == 201
    item = db.scalars(select(ContentItem)).one()
    pack = db.scalars(select(ResearchPack)).one()
    with _web_for(db, item).fetcher() as f:
        research.run_pack(db, pack.id, f)
    assert then_draft(db, pack.id) is True  # research ready → the draft is queued
    assert service.draft(db, item.id) == "ok"
    db.refresh(item)
    return item, clients, users


def _state(c: TestClient, item: ContentItem) -> dict[str, Any]:
    r = c.get(f"/api/videos/{item.id}/script")
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def test_research_leads_to_an_ai_draft_in_script_review(
    db: Session, llm: FakeLLM, login: Login, make_user: MakeUser
) -> None:
    item, c, users = _drafted(db, login, make_user)
    s = _state(c["editor"], item)
    v = s["latest"]
    assert s["status"] == "script_review" and v["number"] == 1 and v["change"] == "AI draft"
    assert v["author_id"] is None and v["requested_by"] == str(users["owner"].id)
    assert v["author_name"] == "AI (asked by owner@example.com)"
    # the AI's c1, c2 became the research pack's claim ids
    ids = [cid for sc in v["payload"]["scenes"] for cid in sc["claim_ids"]]
    assert ids and all(cid in s["claims"] for cid in ids)
    assert [s["claims"][cid]["ref"] for cid in ids] == ["c1", "c2"]
    # checks: one factual sentence without a claim; c2 is single-source; the length fits
    kinds = {(f["kind"], f["scene"]) for f in v["flags"]}
    assert ("unsupported", 2) in kinds and ("single_source", 1) in kinds
    assert not any(f["kind"] == "length" for f in v["flags"]) and 54 <= v["estimated_seconds"] <= 66
    assert v["safety_status"] == "pass" and v["model"] == "claude:claude-opus-5-5"
    assert len(v["payload_hash"]) == 64
    call = next(x for x in llm.calls if x.schema == "Storyboard")
    assert "c1 [verified]" in call.user and call.model == "claude-opus-5-5"
    row = db.scalars(select(CostEntry).where(CostEntry.task == "script_draft")).one()
    assert row.content_item_id == item.id
    # reviewers are told it waits for them; the person who asked for it isn't (they can't approve it)
    told = {n.user_id for n in db.scalars(select(Notification).where(Notification.kind == "review"))}
    assert told == {users["reviewer"].id}


def test_the_approval_rule_and_the_exact_hash(db: Session, login: Login, make_user: MakeUser) -> None:
    item, c, users = _drafted(db, login, make_user, by="owner")
    v = _state(c["owner"], item)["latest"]
    body = {"payload_hash": v["payload_hash"], "notes": "Looks good."}
    # editors can't approve at all; the owner asked for this draft, so can't approve it either
    assert c["editor"].post(f"/api/versions/{v['id']}/approve", json=body).status_code == 403
    r = c["owner"].post(f"/api/versions/{v['id']}/approve", json=body)
    assert r.status_code == 403 and r.json()["code"] == "own_version"
    # a reviewer approves exactly what they saw
    bad = {**body, "payload_hash": "0" * 64}
    assert c["reviewer"].post(f"/api/versions/{v['id']}/approve", json=bad).json()["code"] == "hash_mismatch"
    r = c["reviewer"].post(f"/api/versions/{v['id']}/approve", json=body)
    assert r.status_code == 200 and r.json()["status"] == "production"
    a = r.json()["latest"]["approval"]
    assert a["decision"] == "approved" and a["subject_hash"] == v["payload_hash"] and not a["self_approval"]
    kinds = [
        n.kind for n in db.scalars(select(Notification).where(Notification.user_id == users["owner"].id))
    ]
    assert "approved" in kinds
    assert "script.approved" in set(db.scalars(select(AuditEvent.action)))


def test_with_the_rule_off_a_self_approval_is_marked(db: Session, login: Login, make_user: MakeUser) -> None:
    item, c, _ = _drafted(db, login, make_user, by="owner")
    assert c["owner"].patch("/api/team-settings", json={"approval_rule_enabled": False}).status_code == 200
    v = _state(c["owner"], item)["latest"]
    r = c["owner"].post(f"/api/versions/{v['id']}/approve", json={"payload_hash": v["payload_hash"]})
    assert r.status_code == 200 and r.json()["latest"]["approval"]["self_approval"] is True
    ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "script.approved")).one()
    assert ev.data["self_approval"] is True


def _edit(payload: dict[str, Any], narration: str) -> dict[str, Any]:
    p = copy.deepcopy(payload)
    p["scenes"][3]["narration"] = narration + " " + "word " * 20
    return p


def test_every_edit_is_a_new_version_and_voids_the_approval(
    db: Session, login: Login, make_user: MakeUser
) -> None:
    item, c, _ = _drafted(db, login, make_user, by="editor")
    v1 = _state(c["editor"], item)["latest"]
    assert (
        c["reviewer"]
        .post(f"/api/versions/{v1['id']}/approve", json={"payload_hash": v1["payload_hash"]})
        .is_success
    )
    assert _state(c["editor"], item)["status"] == "production"

    body = {
        "payload": _edit(v1["payload"], "Here is why this matters to you."),
        "based_on_version_id": v1["id"],
    }
    r = c["editor"].post(f"/api/videos/{item.id}/versions", json=body)
    assert r.status_code == 201, r.text
    v2 = r.json()["version"]
    assert v2["number"] == 2 and v2["author_id"] and v2["approval"] is None and r.json()["stale"] is False
    s = _state(c["editor"], item)
    assert s["status"] == "script_review"  # approved v1 doesn't carry over to v2
    assert [x["number"] for x in s["versions"]] == [2, 1] and s["versions"][1]["approval"][
        "decision"
    ] == "approved"
    # the old version can't be approved again, and the new one shows what changed
    r = c["reviewer"].post(f"/api/versions/{v1['id']}/approve", json={"payload_hash": v1["payload_hash"]})
    assert r.json()["code"] == "not_latest"
    changes = c["editor"].get(f"/api/versions/{v2['id']}/diff").json()
    assert [d["path"] for d in changes] == ["scenes[3].narration"]
    # versions can't be changed in the database either
    with pytest.raises(sqlalchemy.exc.DBAPIError):
        db.execute(text("UPDATE content_versions SET change = 'x'"))
    db.rollback()
    # saving the same content again is refused
    same = {"payload": v2["payload"], "based_on_version_id": v2["id"]}
    assert c["editor"].post(f"/api/videos/{item.id}/versions", json=same).json()["code"] == "unchanged"


def test_a_save_based_on_an_older_version_keeps_both_and_shows_the_difference(
    db: Session, login: Login, make_user: MakeUser
) -> None:
    item, c, _ = _drafted(db, login, make_user)
    v1 = _state(c["editor"], item)["latest"]
    first = {"payload": _edit(v1["payload"], "Editor's line."), "based_on_version_id": v1["id"]}
    second = {"payload": _edit(v1["payload"], "Reviewer's line."), "based_on_version_id": v1["id"]}
    assert c["editor"].post(f"/api/videos/{item.id}/versions", json=first).json()["stale"] is False
    r = c["reviewer"].post(f"/api/videos/{item.id}/versions", json=second).json()
    assert r["stale"] is True and r["version"]["number"] == 3
    assert r["others_changes"][0]["path"] == "scenes[3].narration"
    assert r["others_changes"][0]["after"].startswith("Editor's line.")
    assert db.scalar(select(text("count(*)")).select_from(ContentVersion)) == 3


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (
            lambda p: p["scenes"][0]["visual"]["characters"][0].update(poses=["moonwalk"]),
            "invalid_storyboard",
        ),
        (lambda p: p["scenes"][0]["visual"].update(props=["unicorn"]), "invalid_storyboard"),
        (lambda p: p.update(surprise=1), "invalid_storyboard"),
        (lambda p: p["scenes"][0].update(claim_ids=[str(uuid.uuid4())]), "unknown_claim"),
        (lambda p: p.update(scenes=[]), "invalid_storyboard"),
    ],
)
def test_a_storyboard_must_use_what_the_renderer_draws_and_real_claims(
    db: Session, login: Login, make_user: MakeUser, change: Callable[[dict[str, Any]], None], code: str
) -> None:
    item, c, _ = _drafted(db, login, make_user)
    v1 = _state(c["editor"], item)["latest"]
    p = copy.deepcopy(v1["payload"])
    change(p)
    r = c["editor"].post(
        f"/api/videos/{item.id}/versions", json={"payload": p, "based_on_version_id": v1["id"]}
    )
    assert r.status_code == 422 and r.json()["code"] == code


def test_rewriting_a_scene_makes_an_ai_version_the_requester_cannot_approve(
    db: Session, llm: FakeLLM, login: Login, make_user: MakeUser
) -> None:
    item, c, users = _drafted(db, login, make_user, by="editor")
    v1 = _state(c["reviewer"], item)["latest"]
    body = {"based_on_version_id": v1["id"], "scene_index": 1, "request": "Simpler, please."}
    r = c["reviewer"].post(f"/api/videos/{item.id}/rewrite-scene", json=body)
    assert r.status_code == 201, r.text
    v2 = r.json()["version"]
    assert v2["number"] == 2 and v2["author_id"] is None and v2["requested_by"] == str(users["reviewer"].id)
    assert v2["change"].startswith("scene 2 rewritten by AI")
    assert v2["payload"]["scenes"][1]["narration"].startswith("A clearer line")
    assert v2["payload"]["scenes"][0] == v1["payload"]["scenes"][0]  # other scenes untouched
    call = next(x for x in llm.calls if x.schema == "SceneOut")
    assert "Simpler, please." in call.user and "<scene_index>1</scene_index>" in call.user
    hash_ = {"payload_hash": v2["payload_hash"]}
    assert c["reviewer"].post(f"/api/versions/{v2['id']}/approve", json=hash_).json()["code"] == "own_version"
    assert c["owner"].post(f"/api/versions/{v2['id']}/approve", json=hash_).status_code == 200


def test_rejecting_sends_the_script_back_with_the_reason(
    db: Session, login: Login, make_user: MakeUser
) -> None:
    item, c, users = _drafted(db, login, make_user, by="editor")
    v1 = _state(c["reviewer"], item)["latest"]
    r = c["reviewer"].post(
        f"/api/versions/{v1['id']}/reject",
        json={"payload_hash": v1["payload_hash"], "notes": "Scene 3 needs a source."},
    )
    assert r.status_code == 200 and r.json()["status"] == "script"
    note = db.scalars(select(Notification).where(Notification.kind == "rejected")).one()
    assert note.user_id == users["editor"].id and "Scene 3 needs a source." in note.text


def test_comments_on_versions_and_scenes(db: Session, login: Login, make_user: MakeUser) -> None:
    item, c, _ = _drafted(db, login, make_user)
    v1 = _state(c["editor"], item)["latest"]
    r = c["reviewer"].post(f"/api/versions/{v1['id']}/comments", json={"body": "Source?", "scene_index": 2})
    assert r.status_code == 201
    comment = r.json()["comments"][0]
    assert comment["scene_index"] == 2 and comment["version_number"] == 1 and comment["resolved_at"] is None
    bad = c["reviewer"].post(f"/api/versions/{v1['id']}/comments", json={"body": "x", "scene_index": 99})
    assert bad.status_code == 422
    r = c["editor"].post(f"/api/comments/{comment['id']}/resolve")
    assert r.json()["comments"][0]["resolved_by_name"] == "editor@example.com"
    assert c["editor"].post(f"/api/comments/{comment['id']}/resolve").status_code == 409
    board = c["editor"].get("/api/board").json()
    assert board[0]["open_comments"] == 0 and board[0]["latest_version"] == 1


def test_assigning_notifies_and_the_board_shows_it(db: Session, login: Login, make_user: MakeUser) -> None:
    item, c, users = _drafted(db, login, make_user, by="editor")
    card = c["editor"].get("/api/board").json()[0]
    assert (
        card["assignee_name"] == "editor@example.com" and card["status"] == "script_review"
    )  # starter by default
    r = c["editor"].patch(f"/api/videos/{item.id}", json={"assignee_id": str(users["reviewer"].id)})
    assert r.status_code == 200 and r.json()["assignee_name"] == "reviewer@example.com"
    assert c["reviewer"].get("/api/notifications/unread").json()["unread"] == 2  # review + assigned
    kinds = [n["kind"] for n in c["reviewer"].get("/api/notifications").json()]
    assert kinds[0] == "assigned"
    assert c["reviewer"].post("/api/notifications/read", json={}).json()["unread"] == 0
    assert (
        c["editor"].patch(f"/api/videos/{item.id}", json={"assignee_id": str(uuid.uuid4())}).status_code
        == 422
    )


def test_a_failed_draft_is_shown_and_can_be_retried(
    db: Session, llm: FakeLLM, login: Login, make_user: MakeUser
) -> None:
    from aimantra.editorial import storyboard as sb

    llm.on(sb.storyboard_model(), failing("overloaded"))
    users = {"owner": make_user("owner@example.com", "owner")}
    c = login(users["owner"])
    story = add_story(db, "NASA moon rover finds ice", tiers=(1, 2))
    c.post(f"/api/topics/{story.id}/generate")
    item = db.scalars(select(ContentItem)).one()
    assert c.post(f"/api/videos/{item.id}/script/draft").json()["code"] == "no_research"  # research first
    pack = db.scalars(select(ResearchPack)).one()
    with _web_for(db, item).fetcher() as f:
        research.run_pack(db, pack.id, f)
    then_draft(db, pack.id)
    assert service.draft(db, item.id) == "failed"
    s = _state(c, item)
    assert s["status"] == "script" and "overloaded" in s["draft_error"] and s["can_draft"] is True
    assert db.scalars(select(Notification).where(Notification.kind == "draft_failed")).one()
    r = c.post(f"/api/videos/{item.id}/script/draft")
    assert r.status_code == 202 and r.json()["drafting"] is True
    jobs = db.execute(text("SELECT task_name FROM procrastinate_jobs WHERE task_name = 'script.draft'")).all()
    assert len(jobs) == 1


def test_a_blocked_script_cannot_be_approved(
    db: Session, llm: FakeLLM, login: Login, make_user: MakeUser
) -> None:
    none = dict.fromkeys(CategoryScores.model_fields, "none")
    item, c, _ = _drafted(db, login, make_user, by="editor")
    llm.on(
        SafetyVerdict,
        lambda s, u: SafetyVerdict(
            categories=CategoryScores(**{**none, "dangerous_instructions": "high"}),
            banned_topic="",
            reason="Shows a dangerous stunt.",
        ),
    )
    v1 = _state(c["editor"], item)["latest"]
    body = {"payload": _edit(v1["payload"], "Try this at home."), "based_on_version_id": v1["id"]}
    v2 = c["editor"].post(f"/api/videos/{item.id}/versions", json=body).json()["version"]
    assert v2["safety_status"] == "block"
    r = c["reviewer"].post(f"/api/versions/{v2['id']}/approve", json={"payload_hash": v2["payload_hash"]})
    assert r.status_code == 409 and r.json()["code"] == "safety_block"


def test_the_api_uses_the_renderers_catalog() -> None:
    """The storyboard schema comes from a copy of the renderer's catalog; `make catalog` keeps them equal."""
    from pathlib import Path

    from aimantra.editorial import storyboard as sb

    renderer = Path(__file__).resolve().parents[2] / "renderer" / "src" / "catalog.json"
    if not renderer.exists():  # only the API is in its image
        pytest.skip("renderer not checked out")
    assert renderer.read_text() == sb.CATALOG_PATH.read_text(), "run `make catalog`"
    schema = str(sb.storyboard_model().model_json_schema())
    assert all(p in schema for p in sb.catalog()["poses"])
