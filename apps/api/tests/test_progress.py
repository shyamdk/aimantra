"""The progress line on the board: what studio is doing and whose move it is, per viewer."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from aimantra.editorial import service
from aimantra.editorial.models import ContentItem
from aimantra.identity.models import User
from aimantra.research import service as research
from aimantra.research.models import ResearchPack
from fake_llm import FakeLLM, failing
from test_research import _web_for
from test_scripts import _drafted, _state, then_draft
from test_topics import add_story

Login = Callable[[User], TestClient]
MakeUser = Callable[..., User]


def _card(c: TestClient, item: ContentItem) -> dict[str, Any]:
    card = next(x for x in c.get("/api/board").json() if x["id"] == str(item.id))
    return card["progress"]  # type: ignore[no-any-return]


def test_research_in_line_and_then_working(db: Session, login: Login, make_user: MakeUser) -> None:
    c = login(make_user("owner@example.com", "owner"))
    first = add_story(db, "NASA moon rover finds ice", tiers=(1, 2))
    second = add_story(db, "Panda spotted in the wild", tiers=(1, 2))
    assert c.post(f"/api/topics/{first.id}/generate").status_code == 201
    assert c.post(f"/api/topics/{second.id}/generate").status_code == 201
    items = {i.working_title: i for i in db.scalars(select(ContentItem))}
    a, b = items["NASA moon rover finds ice"], items["Panda spotted in the wild"]
    pa, pb = _card(c, a), _card(c, b)
    assert pa["who"] == "studio" and pa["busy"] and pa["text"] == "Research is about to start."
    assert pb["who"] == "studio" and "2nd in line" in pb["text"]
    assert pa["steps"][pa["step"]] == "Research"
    pack = db.scalars(select(ResearchPack).where(ResearchPack.content_item_id == a.id)).one()
    with _web_for(db, a).fetcher() as f:
        research.run_pack(db, pack.id, f)
    then_draft(db, pack.id)
    p = _card(c, a)
    assert p["busy"] and "first script is queued" in p["text"]
    assert "about to start" in _card(c, b)["text"]  # now first in line


def test_review_is_your_turn_only_for_someone_who_may_approve(
    db: Session, login: Login, make_user: MakeUser
) -> None:
    item, c, _ = _drafted(db, login, make_user, by="owner")
    mine = _card(c["owner"], item)  # the owner asked for the draft, so can't approve it
    assert mine["who"] == "others" and not mine["busy"]
    assert "Waiting for reviewer@example.com" in mine["text"] and "you wrote or asked for it" in mine["text"]
    assert mine["steps"][mine["step"]] == "Review"
    theirs = _card(c["reviewer"], item)
    assert theirs["who"] == "you" and theirs["text"].startswith("Your turn: read script v1")
    # approved: pictures and the voice-over are next, for anyone who can edit
    v = _state(c["reviewer"], item)["latest"]
    c["reviewer"].post(f"/api/versions/{v['id']}/approve", json={"payload_hash": v["payload_hash"]})
    p = _card(c["editor"], item)
    assert p["who"] == "you" and p["steps"][p["step"]] == "Pictures and voice"
    assert p["text"].startswith("Script approved. Next:") and "make the voice-over" in p["text"]


def test_a_lone_owner_is_told_why_nobody_can_approve(db: Session, login: Login, make_user: MakeUser) -> None:
    owner = make_user("owner@example.com", "owner")
    c = login(owner)
    story = add_story(db, "NASA moon rover finds ice", tiers=(1, 2))
    c.post(f"/api/topics/{story.id}/generate")
    item = db.scalars(select(ContentItem)).one()
    pack = db.scalars(select(ResearchPack)).one()
    with _web_for(db, item).fetcher() as f:
        research.run_pack(db, pack.id, f)
    then_draft(db, pack.id)
    assert service.draft(db, item.id) == "ok"
    p = _card(c, item)
    assert p["who"] == "problem" and "Nobody else can approve it" in p["text"]
    # with the rule off, the owner may approve their own
    c.patch("/api/team-settings", json={"approval_rule_enabled": False})
    assert _card(c, item)["who"] == "you"


def test_a_failed_draft_is_a_problem(db: Session, llm: FakeLLM, login: Login, make_user: MakeUser) -> None:
    from aimantra.editorial import storyboard as sb

    llm.on(sb.storyboard_model(), failing("overloaded"))
    c = login(make_user("owner@example.com", "owner"))
    story = add_story(db, "NASA moon rover finds ice", tiers=(1, 2))
    c.post(f"/api/topics/{story.id}/generate")
    item = db.scalars(select(ContentItem)).one()
    pack = db.scalars(select(ResearchPack)).one()
    with _web_for(db, item).fetcher() as f:
        research.run_pack(db, pack.id, f)
    then_draft(db, pack.id)
    assert service.draft(db, item.id) == "failed"
    p = _card(c, item)
    assert p["who"] == "problem" and "failed" in p["text"] and p["steps"][p["step"]] == "Script"
