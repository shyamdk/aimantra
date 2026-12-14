"""Identity endpoints. Thin: each checks one permission and calls the service."""

from __future__ import annotations

import base64
import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from aimantra.core.config import get_settings
from aimantra.core.costs import DEFAULT_CAP_INR
from aimantra.core.logging import get_logger
from aimantra.identity import service
from aimantra.identity.deps import (
    DB,
    SESSION_COOKIE,
    Origin,
    client_ip,
    get_google,
    request_origin,
    require,
    signin_rate_limit,
)
from aimantra.identity.google import GoogleError, GoogleOIDC
from aimantra.identity.models import Invite, Role, TeamSettings, User, UserStatus
from aimantra.identity.permissions import Permission, permissions_for
from aimantra.identity.service import Current, IdentityError
from aimantra.identity.tokens import csrf_for, new_token, same

router = APIRouter(prefix="/api")
log = get_logger("identity")

OAUTH_COOKIE = "am_oauth"
OAUTH_COOKIE_PATH = "/api/auth/google"
CALLBACK_PATH = "/api/auth/google/callback"

Google = Annotated[GoogleOIDC, Depends(get_google)]


# ---------------------------------------------------------------- helpers


def _safe_next(path: str | None) -> str:
    """Only same-site paths: never //host or a full URL."""
    if not path or not path.startswith("/") or path.startswith("//") or "\\" in path:
        return "/"
    return path


def _to_signin(error: str) -> RedirectResponse:
    return RedirectResponse(f"/signin?error={error}", status_code=303)


def _set_session_cookie(resp: Response, token: str, origin: Origin | None) -> None:
    resp.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=get_settings().session_days * 86400,
        path="/",
        httponly=True,
        samesite="lax",
        secure=bool(origin and origin.secure),
    )


# ---------------------------------------------------------------- sign-in with Google


@router.get("/auth/google/start", dependencies=[Depends(signin_rate_limit)])
def google_start(request: Request, google: Google, next: str | None = None) -> Response:
    origin = request_origin(request)
    if origin is None:
        return _to_signin("bad_origin")
    state, nonce, verifier = new_token(), new_token(), new_token()
    nxt = base64.urlsafe_b64encode(_safe_next(next).encode()).decode()
    url = google.authorization_url(
        redirect_uri=origin.url + CALLBACK_PATH, state=state, nonce=nonce, verifier=verifier
    )
    resp = RedirectResponse(url, status_code=303)
    resp.set_cookie(
        OAUTH_COOKIE,
        f"{state}.{nonce}.{verifier}.{nxt}",
        max_age=600,
        path=OAUTH_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=origin.secure,
    )
    return resp


@router.get("/auth/google/callback", dependencies=[Depends(signin_rate_limit)])
def google_callback(
    request: Request,
    db: DB,
    google: Google,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> Response:
    origin = request_origin(request)
    parts = (request.cookies.get(OAUTH_COOKIE) or "").split(".")

    def done(resp: Response) -> Response:
        resp.delete_cookie(OAUTH_COOKIE, path=OAUTH_COOKIE_PATH)
        return resp

    if origin is None:
        return done(_to_signin("bad_origin"))
    if error:
        return done(_to_signin("cancelled"))
    if len(parts) != 4 or not state or not code or not same(state, parts[0]):
        return done(_to_signin("expired"))
    _, nonce, verifier, nxt = parts
    try:
        ident = google.exchange(
            code=code, redirect_uri=origin.url + CALLBACK_PATH, verifier=verifier, nonce=nonce
        )
    except GoogleError as e:
        log.warning("google_signin_failed", reason=str(e))
        return done(_to_signin("google"))
    try:
        user = service.complete_google_signin(db, ident)
    except IdentityError as e:
        db.rollback()
        service.record(db, "auth.signin_refused", actor=None, data={"email": ident.email, "reason": e.code})
        db.commit()
        return done(_to_signin(e.code))
    token = service.start_session(
        db, user, method="google", ip=client_ip(request), user_agent=request.headers.get("user-agent")
    )
    db.commit()
    try:
        dest = _safe_next(base64.urlsafe_b64decode(nxt.encode()).decode())
    except ValueError:
        dest = "/"
    resp = RedirectResponse(dest, status_code=303)
    _set_session_cookie(resp, token, origin)
    return done(resp)


@router.get("/auth/link/{token}", dependencies=[Depends(signin_rate_limit)])
def login_link(token: str, request: Request, db: DB) -> Response:
    try:
        user = service.use_login_link(db, token)
    except IdentityError as e:
        db.rollback()
        return _to_signin(e.code)
    session_token = service.start_session(
        db, user, method="link", ip=client_ip(request), user_agent=request.headers.get("user-agent")
    )
    db.commit()
    resp = RedirectResponse("/", status_code=303)
    _set_session_cookie(resp, session_token, request_origin(request))
    return resp


@router.post("/auth/signout")
def signout(db: DB, cur: Annotated[Current, Depends(require(Permission.self))]) -> Response:
    service.end_session(db, cur)
    db.commit()
    resp = Response(status_code=204)
    resp.delete_cookie(SESSION_COOKIE, path="/")
    return resp


# ---------------------------------------------------------------- who am I


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str | None
    avatar_url: str | None
    role: Role
    status: UserStatus
    last_seen_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, u: User) -> UserOut:
        return cls.model_validate(u, from_attributes=True)


class MeOut(BaseModel):
    user: UserOut
    permissions: list[str]
    csrf_token: str


@router.get("/me")
def me(request: Request, cur: Annotated[Current, Depends(require(Permission.self))]) -> MeOut:
    return MeOut(
        user=UserOut.of(cur.user),
        permissions=permissions_for(cur.user.role),
        csrf_token=csrf_for(request.cookies.get(SESSION_COOKIE, "")),
    )


# ---------------------------------------------------------------- people (Owner only)


class InviteOut(BaseModel):
    id: uuid.UUID
    email: str
    role: Role
    expires_at: datetime
    created_at: datetime


class PeopleOut(BaseModel):
    users: list[UserOut]
    invites: list[InviteOut]


class InviteIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: Role


class PersonPatch(BaseModel):
    role: Role | None = None
    status: UserStatus | None = None


TeamManager = Annotated[Current, Depends(require(Permission.team_manage))]


def _invite_out(i: Invite) -> InviteOut:
    return InviteOut.model_validate(i, from_attributes=True)


@router.get("/people")
def people(db: DB, cur: TeamManager) -> PeopleOut:
    users, invites = service.list_people(db)
    return PeopleOut(users=[UserOut.of(u) for u in users], invites=[_invite_out(i) for i in invites])


@router.post("/invites", status_code=201)
def create_invite(body: InviteIn, db: DB, cur: TeamManager) -> InviteOut:
    inv = service.invite(db, actor=cur.user, email=body.email, role=body.role)
    db.commit()
    return _invite_out(inv)


@router.delete("/invites/{invite_id}", status_code=204)
def delete_invite(invite_id: uuid.UUID, db: DB, cur: TeamManager) -> Response:
    service.revoke_invite(db, actor=cur.user, invite_id=invite_id)
    db.commit()
    return Response(status_code=204)


@router.patch("/people/{user_id}")
def patch_person(user_id: uuid.UUID, body: PersonPatch, db: DB, cur: TeamManager) -> UserOut:
    user = service.update_person(db, actor=cur.user, user_id=user_id, role=body.role, status=body.status)
    db.commit()
    return UserOut.of(user)


@router.post("/people/{user_id}/revoke-sessions")
def revoke_sessions(user_id: uuid.UUID, db: DB, cur: TeamManager) -> dict[str, int]:
    n = service.revoke_person_sessions(db, actor=cur.user, user_id=user_id)
    db.commit()
    return {"revoked": n}


# ---------------------------------------------------------------- activity log


class ActivityOut(BaseModel):
    id: uuid.UUID
    at: datetime
    action: str
    actor: UserOut | None
    subject_type: str | None
    subject_id: str | None
    data: dict[str, Any]


@router.get("/activity")
def activity(
    db: DB,
    cur: Annotated[Current, Depends(require(Permission.activity_view))],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    before: datetime | None = None,
    actor_id: uuid.UUID | None = None,
) -> list[ActivityOut]:
    rows = service.list_activity(db, limit=limit, before=before, actor_id=actor_id)
    return [
        ActivityOut(
            id=ev.id,
            at=ev.created_at,
            action=ev.action,
            actor=UserOut.of(u) if u else None,
            subject_type=ev.subject_type,
            subject_id=ev.subject_id,
            data=ev.data,
        )
        for ev, u in rows
    ]


# ---------------------------------------------------------------- team settings


class TeamSettingsOut(BaseModel):
    approval_rule_enabled: bool
    monthly_cap_inr: int  # paid AI calls stop once this month's spend reaches it


class TeamSettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_rule_enabled: bool | None = None
    monthly_cap_inr: int | None = Field(default=None, ge=0, le=1_000_000)


def _settings_out(ts: TeamSettings) -> TeamSettingsOut:
    cap = DEFAULT_CAP_INR if ts.monthly_cap_inr is None else ts.monthly_cap_inr
    return TeamSettingsOut(approval_rule_enabled=ts.approval_rule_enabled, monthly_cap_inr=cap)


@router.get("/team-settings")
def team_settings(
    db: DB, cur: Annotated[Current, Depends(require(Permission.settings_view))]
) -> TeamSettingsOut:
    ts = service.get_team_settings(db)
    db.commit()
    return _settings_out(ts)


@router.patch("/team-settings")
def patch_team_settings(
    body: TeamSettingsPatch, db: DB, cur: Annotated[Current, Depends(require(Permission.settings_manage))]
) -> TeamSettingsOut:
    ts = service.get_team_settings(db)
    if body.approval_rule_enabled is not None:
        ts = service.set_approval_rule(db, actor=cur.user, enabled=body.approval_rule_enabled)
    if body.monthly_cap_inr is not None:
        ts = service.set_monthly_cap(db, actor=cur.user, cap_inr=body.monthly_cap_inr)
    db.commit()
    return _settings_out(ts)
