"""People, invites, team settings and the activity log; plus the every-endpoint-by-every-role matrix."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from aimantra.identity.deps import PUBLIC_PATHS
from aimantra.identity.models import AuditEvent, Role, User
from aimantra.identity.permissions import ROLE_PERMISSIONS, Permission

Login = Callable[[User], TestClient]
MakeUser = Callable[..., User]


# ---------------------------------------------------------------- people and invites


def test_owner_invites_lists_and_cancels(login: Login, make_user: MakeUser) -> None:
    owner = login(make_user("o@example.com", "owner"))
    r = owner.post("/api/invites", json={"email": "B@Example.com", "role": "reviewer"})
    assert r.status_code == 201, r.text
    inv = r.json()
    assert (inv["email"], inv["role"]) == ("b@example.com", "reviewer")
    people = owner.get("/api/people").json()
    assert [u["email"] for u in people["users"]] == ["o@example.com"]
    assert [i["email"] for i in people["invites"]] == ["b@example.com"]
    assert owner.delete(f"/api/invites/{inv['id']}").status_code == 204
    assert owner.get("/api/people").json()["invites"] == []
    assert owner.delete(f"/api/invites/{inv['id']}").status_code == 404


def test_reinviting_replaces_the_pending_invite(login: Login, make_user: MakeUser) -> None:
    owner = login(make_user("o@example.com", "owner"))
    owner.post("/api/invites", json={"email": "b@example.com", "role": "editor"})
    owner.post("/api/invites", json={"email": "b@example.com", "role": "reviewer"})
    invites = owner.get("/api/people").json()["invites"]
    assert [(i["email"], i["role"]) for i in invites] == [("b@example.com", "reviewer")]


def test_cannot_invite_an_existing_person_or_a_bad_email(login: Login, make_user: MakeUser) -> None:
    owner = login(make_user("o@example.com", "owner"))
    assert owner.post("/api/invites", json={"email": "o@example.com", "role": "editor"}).status_code == 409
    assert owner.post("/api/invites", json={"email": "not an email", "role": "editor"}).status_code == 400
    assert owner.post("/api/invites", json={"email": "x@example.com", "role": "admin"}).status_code == 422


def test_role_change_is_logged(login: Login, make_user: MakeUser, db: Session) -> None:
    owner_user = make_user("o@example.com", "owner")
    owner = login(owner_user)
    person = make_user("p@example.com", "editor")
    r = owner.patch(f"/api/people/{person.id}", json={"role": "reviewer"})
    assert r.json()["role"] == "reviewer"
    ev = db.scalar(select(AuditEvent).where(AuditEvent.action == "user.role_changed"))
    assert (
        ev is not None
        and ev.actor_id == owner_user.id
        and ev.data == {"email": "p@example.com", "from": "editor", "to": "reviewer"}
    )


def test_the_last_owner_cannot_be_removed(login: Login, make_user: MakeUser) -> None:
    me = make_user("o@example.com", "owner")
    owner = login(me)
    assert owner.patch(f"/api/people/{me.id}", json={"role": "editor"}).status_code == 409
    assert owner.patch(f"/api/people/{me.id}", json={"status": "disabled"}).status_code == 409
    other = make_user("o2@example.com", "owner")
    assert owner.patch(f"/api/people/{other.id}", json={"role": "editor"}).status_code == 200
    assert owner.patch(f"/api/people/{me.id}", json={"status": "invited"}).status_code == 400


def test_re_enabling_lets_the_person_sign_in_again(login: Login, make_user: MakeUser) -> None:
    owner = login(make_user("o@example.com", "owner"))
    person = make_user("p@example.com")
    owner.patch(f"/api/people/{person.id}", json={"status": "disabled"})
    assert owner.patch(f"/api/people/{person.id}", json={"status": "active"}).json()["status"] == "active"
    assert login(person).get("/api/me").status_code == 200


# ---------------------------------------------------------------- team settings and activity


def test_approval_rule_setting(login: Login, make_user: MakeUser, db: Session) -> None:
    owner = login(make_user("o@example.com", "owner"))
    editor = login(make_user("e@example.com", "editor"))
    assert editor.get("/api/team-settings").json() == {"approval_rule_enabled": True, "monthly_cap_inr": 2000}
    assert editor.patch("/api/team-settings", json={"approval_rule_enabled": False}).status_code == 403
    assert owner.patch("/api/team-settings", json={"approval_rule_enabled": False}).json() == {
        "approval_rule_enabled": False,
        "monthly_cap_inr": 2000,
    }
    assert editor.get("/api/team-settings").json()["approval_rule_enabled"] is False
    ev = db.scalar(select(AuditEvent).where(AuditEvent.action == "settings.approval_rule"))
    assert ev is not None and ev.data == {"enabled": False}


def test_activity_shows_who_did_what_newest_first(login: Login, make_user: MakeUser) -> None:
    owner_user = make_user("o@example.com", "owner")
    owner = login(owner_user)
    owner.post("/api/invites", json={"email": "b@example.com", "role": "reviewer"})
    events = owner.get("/api/activity").json()
    assert [e["action"] for e in events][:2] == ["invite.created", "auth.signin"]
    assert events[0]["actor"]["email"] == "o@example.com"
    assert events[0]["data"] == {"email": "b@example.com", "role": "reviewer"}
    mine = owner.get("/api/activity", params={"actor_id": str(owner_user.id), "limit": 1}).json()
    assert len(mine) == 1
    older = owner.get("/api/activity", params={"before": events[0]["at"]}).json()
    assert events[0]["id"] not in {e["id"] for e in older}


def test_activity_log_is_append_only(make_user: MakeUser, db: Session) -> None:
    from aimantra.identity import service

    service.record(db, "test.event", actor=make_user("a@example.com"))
    db.commit()
    for stmt in ("UPDATE audit_events SET action = 'x'", "DELETE FROM audit_events"):
        with pytest.raises(DBAPIError, match="append-only"):
            db.execute(text(stmt))
        db.rollback()


# ---------------------------------------------------------------- every endpoint, every role


def _routes(app: FastAPI) -> list[APIRoute]:
    from aimantra.main import ROUTERS

    routes = [r for router in ROUTERS for r in router.routes if isinstance(r, APIRoute)]
    # nothing is served that isn't in ROUTERS (the OpenAPI schema lists every served path)
    assert {r.path for r in routes} == set(app.openapi()["paths"])
    return routes


def _permission(route: APIRoute) -> Permission | None:
    stack = list(route.dependant.dependencies)
    while stack:
        dep = stack.pop()
        if (p := getattr(dep.call, "permission", None)) is not None:
            return p  # type: ignore[no-any-return]
        stack.extend(dep.dependencies)
    return None


def test_every_endpoint_declares_a_permission_or_is_listed_public(app: FastAPI) -> None:
    unguarded = {r.path for r in _routes(app) if _permission(r) is None}
    health = {p for p in unguarded if p.startswith("/health/")}
    assert health == {"/health/live", "/health/ready"}
    assert unguarded - health == PUBLIC_PATHS


def _calls(app: FastAPI) -> list[tuple[str, str, Permission]]:
    out = []
    for r in _routes(app):
        perm = _permission(r)
        if perm is None:
            continue
        path = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), r.path)
        out.extend((m, path, perm) for m in sorted(r.methods))
    return out


def _call(c: TestClient, method: str, path: str) -> int:
    kwargs: dict[str, Any] = {} if method in {"GET", "DELETE"} else {"json": {}}
    return c.request(method, path, **kwargs).status_code


def test_signed_out_gets_401_everywhere(app: FastAPI, client: TestClient) -> None:
    calls = _calls(app)
    assert len(calls) >= 9
    for method, path, _ in calls:
        assert _call(client, method, path) == 401, (method, path)


@pytest.mark.parametrize("role", list(Role))
def test_role_matrix(role: Role, app: FastAPI, login: Login, make_user: MakeUser) -> None:
    make_user("keeper@example.com", "owner")  # so an Owner under test is never the last one
    c = login(make_user(f"{role.value}@example.com", role.value))
    for method, path, perm in _calls(app):
        if path == "/api/auth/signout":
            continue  # would end this client's session; covered in the sign-in tests
        status = _call(c, method, path)
        if role in ROLE_PERMISSIONS[perm]:
            assert status not in (401, 403), (role, method, path, status)
        else:
            assert status == 403, (role, method, path, status)
