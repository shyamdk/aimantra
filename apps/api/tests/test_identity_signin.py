"""Google sign-in, sessions, CSRF, emergency links and rate limits (F1 acceptance)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from aimantra.core.db import utcnow
from aimantra.identity import cli, service
from aimantra.identity.deps import SESSION_COOKIE
from aimantra.identity.models import AuditEvent, Invite, LoginLink, Role, User, UserSession, UserStatus
from fake_google import FakeGoogle


def google_signin(
    client: TestClient, google: FakeGoogle, *, next: str = "/", **claims: Any
) -> tuple[int, str]:
    """Walk the whole flow: start → Google (fake) → callback. Returns the final status and Location."""
    start = client.get("/api/auth/google/start", params={"next": next})
    assert start.status_code == 303, start.text
    code, state = google.approve(start.headers["location"], **claims)
    cb = client.get("/api/auth/google/callback", params={"code": code, "state": state})
    return cb.status_code, cb.headers.get("location", "")


def actions(db: Session) -> list[str]:
    db.expire_all()
    return [e.action for e in db.scalars(select(AuditEvent).order_by(AuditEvent.created_at))]


def invite(db: Session, email: str, role: Role = Role.editor, days: int = 7) -> Invite:
    inv = Invite(email=email, role=role, expires_at=utcnow() + timedelta(days=days))
    db.add(inv)
    db.commit()
    return inv


# ---------------------------------------------------------------- the authorization request


def test_start_redirects_to_google_with_pkce_state_and_nonce(client: TestClient) -> None:
    r = client.get("/api/auth/google/start")
    assert r.status_code == 303
    url = urlparse(r.headers["location"])
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert url.netloc == "accounts.google.com"
    assert q["redirect_uri"] == "http://testserver/api/auth/google/callback"
    assert q["scope"] == "openid email profile"
    assert q["code_challenge_method"] == "S256"
    assert q["state"] and q["nonce"] and q["code_challenge"]
    cookie = r.headers["set-cookie"]
    assert "am_oauth=" in cookie and "HttpOnly" in cookie and "Path=/api/auth/google" in cookie


def test_redirect_uri_follows_the_allowed_origin_and_https_cookies_are_secure(app: Any) -> None:
    c = TestClient(app, base_url="https://studio.example", follow_redirects=False)
    r = c.get("/api/auth/google/start")
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["redirect_uri"] == ["https://studio.example/api/auth/google/callback"]
    assert "Secure" in r.headers["set-cookie"]


def test_unknown_origin_is_refused(client: TestClient) -> None:
    r = client.get("/api/auth/google/start", headers={"x-forwarded-host": "evil.example"})
    assert r.status_code == 303
    assert r.headers["location"] == "/signin?error=bad_origin"


# ---------------------------------------------------------------- who may sign in


def test_invited_person_signs_in_and_becomes_active(
    client: TestClient, google: FakeGoogle, db: Session
) -> None:
    invite(db, "new@example.com", Role.reviewer)
    status, loc = google_signin(
        client, google, next="/videos", sub="g-1", email="New@Example.com", name="New"
    )
    assert (status, loc) == (303, "/videos")
    user = db.scalar(select(User).where(User.email == "new@example.com"))
    assert user is not None
    assert (user.role, user.status, user.google_sub, user.name) == (
        Role.reviewer,
        UserStatus.active,
        "g-1",
        "New",
    )
    me = client.get("/api/me").json()
    assert me["user"]["email"] == "new@example.com"
    assert "activity.view" in me["permissions"] and "team.manage" not in me["permissions"]
    assert actions(db) == ["invite.accepted", "auth.signin"]


def test_session_cookie_is_httponly_lax(client: TestClient, google: FakeGoogle, db: Session) -> None:
    invite(db, "a@example.com")
    start = client.get("/api/auth/google/start")
    code, state = google.approve(start.headers["location"], sub="g", email="a@example.com")
    cb = client.get("/api/auth/google/callback", params={"code": code, "state": state})
    cookies = cb.headers.get_list("set-cookie")
    session = next(c for c in cookies if c.startswith(f"{SESSION_COOKIE}="))
    assert "HttpOnly" in session and "SameSite=lax" in session and "Max-Age=1209600" in session
    assert any(c.startswith("am_oauth=") and "Max-Age=0" in c for c in cookies)  # one-use flow cookie


def test_uninvited_account_is_refused_and_logged(client: TestClient, google: FakeGoogle, db: Session) -> None:
    _, loc = google_signin(client, google, sub="g-2", email="stranger@example.com")
    assert loc == "/signin?error=not_invited"
    assert client.get("/api/me").status_code == 401
    assert db.scalar(select(User)) is None
    ev = db.scalar(select(AuditEvent).where(AuditEvent.action == "auth.signin_refused"))
    assert ev is not None and ev.data == {"email": "stranger@example.com", "reason": "not_invited"}


def test_unverified_email_is_refused(client: TestClient, google: FakeGoogle, db: Session) -> None:
    invite(db, "a@example.com")
    _, loc = google_signin(client, google, sub="g", email="a@example.com", email_verified=False)
    assert loc == "/signin?error=unverified"


def test_changed_google_subject_for_same_email_is_refused(
    client: TestClient, google: FakeGoogle, make_user: Callable[..., User]
) -> None:
    make_user("owner@example.com", "owner", sub="original-sub")
    _, loc = google_signin(client, google, sub="someone-else", email="owner@example.com")
    assert loc == "/signin?error=account_mismatch"
    _, loc = google_signin(client, google, sub="original-sub", email="owner@example.com")
    assert loc == "/"


def test_first_signin_pins_the_subject(
    client: TestClient, google: FakeGoogle, make_user: Callable[..., User], db: Session
) -> None:
    make_user("owner@example.com", "owner")  # from make create-owner: no subject yet
    _, loc = google_signin(client, google, sub="sub-1", email="owner@example.com")
    assert loc == "/"
    db.expire_all()
    assert db.scalar(select(User.google_sub)) == "sub-1"


def test_expired_and_revoked_invites_are_refused(client: TestClient, google: FakeGoogle, db: Session) -> None:
    invite(db, "late@example.com", days=-1)
    _, loc = google_signin(client, google, sub="g", email="late@example.com")
    assert loc == "/signin?error=not_invited"
    inv = invite(db, "gone@example.com")
    inv.revoked_at = utcnow()
    db.commit()
    _, loc = google_signin(client, google, sub="g2", email="gone@example.com")
    assert loc == "/signin?error=not_invited"


def test_disabled_person_cannot_sign_in(
    client: TestClient, google: FakeGoogle, make_user: Callable[..., User]
) -> None:
    make_user("off@example.com", status="disabled", sub="g")
    _, loc = google_signin(client, google, sub="g", email="off@example.com")
    assert loc == "/signin?error=disabled"


# ---------------------------------------------------------------- tampering


def test_state_mismatch_is_refused(client: TestClient, google: FakeGoogle, db: Session) -> None:
    invite(db, "a@example.com")
    start = client.get("/api/auth/google/start")
    code, _ = google.approve(start.headers["location"], sub="g", email="a@example.com")
    r = client.get("/api/auth/google/callback", params={"code": code, "state": "forged"})
    assert r.headers["location"] == "/signin?error=expired"
    assert google.token_requests == []  # never exchanged


def test_callback_without_flow_cookie_is_refused(app: Any, google: FakeGoogle, db: Session) -> None:
    invite(db, "a@example.com")
    attacker = TestClient(app, follow_redirects=False)
    start = attacker.get("/api/auth/google/start")
    code, state = google.approve(start.headers["location"], sub="g", email="a@example.com")
    victim = TestClient(app, follow_redirects=False)  # login CSRF: a link with someone else's code
    r = victim.get("/api/auth/google/callback", params={"code": code, "state": state})
    assert r.headers["location"] == "/signin?error=expired"


def test_wrong_nonce_or_audience_or_key_is_refused(
    client: TestClient, google: FakeGoogle, db: Session
) -> None:
    invite(db, "a@example.com")
    for bad in ({"nonce": "other"}, {"aud": "another-app"}, {"iss": "https://evil.example"}):
        start = client.get("/api/auth/google/start")
        code, state = google.approve(start.headers["location"], sub="g", email="a@example.com", **bad)
        r = client.get("/api/auth/google/callback", params={"code": code, "state": state})
        assert r.headers["location"] == "/signin?error=google", bad


def test_token_signed_by_another_key_is_rejected(google: FakeGoogle) -> None:
    from cryptography.hazmat.primitives.asymmetric import rsa

    from aimantra.identity.google import GoogleError

    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    forged = google.id_token({"sub": "x", "email": "a@example.com", "nonce": "n"}, key=other)
    with pytest.raises(GoogleError):
        google.client.verify(forged, nonce="n")


def test_google_cancel_returns_to_signin(client: TestClient) -> None:
    client.get("/api/auth/google/start")
    r = client.get("/api/auth/google/callback", params={"error": "access_denied"})
    assert r.headers["location"] == "/signin?error=cancelled"


def test_next_cannot_leave_the_site(client: TestClient, google: FakeGoogle, db: Session) -> None:
    invite(db, "a@example.com")
    _, loc = google_signin(client, google, next="//evil.example/x", sub="g", email="a@example.com")
    assert loc == "/"


# ---------------------------------------------------------------- sessions and CSRF


def test_signed_out_requests_get_401(client: TestClient, db: Session) -> None:
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", cookies={SESSION_COOKIE: "made-up"}).status_code == 401


def test_signout_ends_the_session(
    login: Callable[[User], TestClient], make_user: Callable[..., User], db: Session
) -> None:
    c = login(make_user("a@example.com"))
    token = c.cookies[SESSION_COOKIE]
    assert c.post("/api/auth/signout").status_code == 204
    again = TestClient(c.app, cookies={SESSION_COOKIE: token})
    assert again.get("/api/me").status_code == 401
    assert "auth.signout" in actions(db)


def test_state_changes_need_the_csrf_token(
    login: Callable[[User], TestClient], make_user: Callable[..., User]
) -> None:
    c = login(make_user("o@example.com", "owner"))
    payload = {"approval_rule_enabled": False}
    no_header = TestClient(c.app, cookies=dict(c.cookies))
    assert no_header.patch("/api/team-settings", json=payload).status_code == 403
    wrong = TestClient(c.app, cookies=dict(c.cookies), headers={"x-csrf-token": "nope"})
    assert wrong.patch("/api/team-settings", json=payload).status_code == 403
    assert (
        c.patch("/api/team-settings", json=payload, headers={"origin": "https://evil.example"}).status_code
        == 403
    )
    assert c.patch("/api/team-settings", json=payload).status_code == 200


def test_me_returns_the_csrf_token_for_the_page(
    login: Callable[[User], TestClient], make_user: Callable[..., User]
) -> None:
    c = login(make_user("a@example.com"))
    assert c.get("/api/me").json()["csrf_token"] == c.headers["x-csrf-token"]


def test_expired_session_stops_working(
    login: Callable[[User], TestClient], make_user: Callable[..., User], db: Session
) -> None:
    c = login(make_user("a@example.com"))
    db.execute(text("UPDATE sessions SET expires_at = now() - interval '1 second'"))
    db.commit()
    assert c.get("/api/me").status_code == 401


def test_disabling_a_person_ends_their_sessions_at_once(
    login: Callable[[User], TestClient], make_user: Callable[..., User], db: Session
) -> None:
    owner = login(make_user("o@example.com", "owner"))
    person = make_user("p@example.com")
    theirs = login(person)
    assert theirs.get("/api/me").status_code == 200
    assert owner.patch(f"/api/people/{person.id}", json={"status": "disabled"}).status_code == 200
    assert theirs.get("/api/me").status_code == 401
    db.expire_all()
    assert all(s.revoked_at for s in db.scalars(select(UserSession).where(UserSession.user_id == person.id)))


def test_owner_can_revoke_sessions_without_disabling(
    login: Callable[[User], TestClient], make_user: Callable[..., User]
) -> None:
    owner = login(make_user("o@example.com", "owner"))
    person = make_user("p@example.com")
    theirs = login(person)
    r = owner.post(f"/api/people/{person.id}/revoke-sessions")
    assert r.json() == {"revoked": 1}
    assert theirs.get("/api/me").status_code == 401


# ---------------------------------------------------------------- emergency links and the CLI


def test_login_link_works_once_and_is_logged(
    client: TestClient, make_user: Callable[..., User], db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    make_user("o@example.com", "owner")
    assert cli.main(["login-link", "o@example.com"]) == 0
    url = capsys.readouterr().out.strip().splitlines()[-1]
    assert url.startswith("http://testserver/api/auth/link/")
    path = urlparse(url).path
    r = client.get(path)
    assert (r.status_code, r.headers["location"]) == (303, "/")
    assert client.get("/api/me").status_code == 200
    assert TestClient(client.app, follow_redirects=False).get(path).headers["location"] == (
        "/signin?error=link_invalid"
    )
    assert {"auth.login_link_created", "auth.login_link_used"} <= set(actions(db))
    assert db.scalar(select(LoginLink.token_hash)) != path.rsplit("/", 1)[1]  # only the hash is stored


def test_login_link_expires(client: TestClient, make_user: Callable[..., User], db: Session) -> None:
    make_user("o@example.com", "owner")
    token = service.create_login_link(db, "o@example.com")
    db.execute(text("UPDATE login_links SET expires_at = now() - interval '1 second'"))
    db.commit()
    assert client.get(f"/api/auth/link/{token}").headers["location"] == "/signin?error=link_invalid"


def test_create_owner_cli(db: Session, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["create-owner", "Boss@Example.com"]) == 0
    user = db.scalar(select(User))
    assert user is not None and (user.email, user.role, user.status) == (
        "boss@example.com",
        Role.owner,
        "active",
    )
    assert cli.main(["login-link", "nobody@example.com"]) == 1
    assert "No active user" in capsys.readouterr().err


# ---------------------------------------------------------------- rate limit


def test_signin_is_rate_limited_per_ip(client: TestClient) -> None:
    codes = [client.get("/api/auth/google/start").status_code for _ in range(21)]
    assert codes[:20] == [303] * 20 and codes[20] == 429
    other = client.get("/api/auth/google/start", headers={"x-forwarded-for": "10.0.0.2"})
    assert other.status_code == 303
