"""Identity service: who may sign in, sessions, invites, emergency links, team settings, activity.

Route handlers call these functions; other modules use `record` and `get_team_settings` only."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from aimantra.core.config import get_settings
from aimantra.core.db import utcnow
from aimantra.identity.google import GoogleIdentity
from aimantra.identity.models import (
    AuditEvent,
    Invite,
    LoginLink,
    Role,
    TeamSettings,
    User,
    UserSession,
    UserStatus,
)
from aimantra.identity.tokens import hash_token, new_token

LOGIN_LINK_MINUTES = 15
LAST_SEEN_EVERY = timedelta(minutes=5)


class IdentityError(Exception):
    """A refusal with a short code the sign-in page can explain."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def normalise_email(email: str) -> str:
    e = email.strip().lower()
    if "@" not in e or len(e) > 320 or " " in e:
        raise IdentityError("bad_email", "That doesn't look like an email address.")
    return e


# ---------------------------------------------------------------- activity log


def record(
    db: Session,
    action: str,
    *,
    actor: User | None,
    subject_type: str | None = None,
    subject_id: object | None = None,
    data: dict[str, Any] | None = None,
) -> AuditEvent:
    """Append one activity event. Never updated or deleted."""
    ev = AuditEvent(
        actor_id=actor.id if actor else None,
        action=action,
        subject_type=subject_type,
        subject_id=str(subject_id) if subject_id is not None else None,
        data=data or {},
    )
    db.add(ev)
    return ev


def list_activity(
    db: Session, *, limit: int, before: datetime | None, actor_id: uuid.UUID | None
) -> list[tuple[AuditEvent, User | None]]:
    q = select(AuditEvent, User).outerjoin(User, User.id == AuditEvent.actor_id)
    if before:
        q = q.where(AuditEvent.created_at < before)
    if actor_id:
        q = q.where(AuditEvent.actor_id == actor_id)
    rows = db.execute(q.order_by(AuditEvent.created_at.desc(), AuditEvent.id).limit(limit)).all()
    return [(ev, user) for ev, user in rows]


# ---------------------------------------------------------------- sign-in


def complete_google_signin(db: Session, ident: GoogleIdentity) -> User:
    """Decide whether this Google account may sign in. Commits nothing; the caller does."""
    if not ident.email_verified:
        raise IdentityError("unverified", "Google hasn't verified this email address.")
    email = normalise_email(ident.email)
    user = db.scalar(select(User).where(User.email == email))
    by_sub = db.scalar(select(User).where(User.google_sub == ident.sub))
    if by_sub is not None and by_sub is not user:
        raise IdentityError("account_mismatch", "This Google account is linked to a different person.")

    if user is not None:
        if user.status == UserStatus.disabled:
            raise IdentityError("disabled", "This account has been disabled. Ask the Owner.")
        if user.google_sub is not None and user.google_sub != ident.sub:
            raise IdentityError(
                "account_mismatch", "This email now belongs to a different Google account than before."
            )
        if user.google_sub is None:
            user.google_sub = ident.sub
        user.status = UserStatus.active
    else:
        invite = pending_invite(db, email)
        if invite is None:
            raise IdentityError("not_invited", "This Google account hasn't been invited.")
        user = User(email=email, role=invite.role, status=UserStatus.active, google_sub=ident.sub)
        db.add(user)
        db.flush()
        invite.accepted_at = utcnow()
        record(db, "invite.accepted", actor=user, subject_type="invite", subject_id=invite.id)
    user.name = ident.name or user.name
    user.avatar_url = ident.picture or user.avatar_url
    return user


def start_session(db: Session, user: User, *, method: str, ip: str | None, user_agent: str | None) -> str:
    token = new_token()
    now = utcnow()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=now + timedelta(days=get_settings().session_days),
            ip=ip,
            user_agent=(user_agent or "")[:400] or None,
            method=method,
        )
    )
    user.last_seen_at = now
    record(db, "auth.signin", actor=user, subject_type="user", subject_id=user.id, data={"method": method})
    return token


@dataclass(frozen=True)
class Current:
    user: User
    session: UserSession


def session_user(db: Session, token: str) -> Current | None:
    """The signed-in person for a session token, or None. Checked on every request, so a disabled
    user or a revoked session stops working at once."""
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == hash_token(token))
    ).first()
    if row is None:
        return None
    sess, user = row
    now = utcnow()
    if sess.revoked_at is not None or sess.expires_at <= now or user.status != UserStatus.active:
        return None
    if user.last_seen_at is None or now - user.last_seen_at > LAST_SEEN_EVERY:
        user.last_seen_at = now
        db.commit()
    return Current(user=user, session=sess)


def end_session(db: Session, current: Current) -> None:
    current.session.revoked_at = utcnow()
    record(db, "auth.signout", actor=current.user, subject_type="user", subject_id=current.user.id)


def revoke_sessions(db: Session, user: User) -> int:
    result = db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    return int(getattr(result, "rowcount", 0) or 0)


# ---------------------------------------------------------------- emergency links (host laptop only)


def create_login_link(db: Session, email: str) -> str:
    user = db.scalar(select(User).where(User.email == normalise_email(email)))
    if user is None or user.status != UserStatus.active:
        raise IdentityError("no_user", f"No active user with email {email}.")
    token = new_token()
    db.add(
        LoginLink(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=utcnow() + timedelta(minutes=LOGIN_LINK_MINUTES),
            created_by_cli=True,
        )
    )
    record(db, "auth.login_link_created", actor=None, subject_type="user", subject_id=user.id)
    return token


def use_login_link(db: Session, token: str) -> User:
    """Consume a link exactly once (an atomic UPDATE, so two clicks can't both succeed)."""
    now = utcnow()
    link_id = db.scalar(
        update(LoginLink)
        .where(
            LoginLink.token_hash == hash_token(token),
            LoginLink.used_at.is_(None),
            LoginLink.expires_at > now,
        )
        .values(used_at=now)
        .returning(LoginLink.id)
    )
    if link_id is None:
        raise IdentityError("link_invalid", "This sign-in link has expired or was already used.")
    link = db.get(LoginLink, link_id)
    user = db.get(User, link.user_id) if link else None
    if user is None or user.status != UserStatus.active:
        raise IdentityError("disabled", "This account has been disabled. Ask the Owner.")
    record(db, "auth.login_link_used", actor=user, subject_type="user", subject_id=user.id)
    return user


def create_owner(db: Session, email: str) -> User:
    """`make create-owner`: the first Owner, or promote an existing person. Signs in with Google later."""
    email = normalise_email(email)
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, role=Role.owner, status=UserStatus.active)
        db.add(user)
        db.flush()
    else:
        user.role = Role.owner
        user.status = UserStatus.active
    record(
        db, "user.owner_created", actor=None, subject_type="user", subject_id=user.id, data={"email": email}
    )
    return user


# ---------------------------------------------------------------- people and invites


def pending_invite(db: Session, email: str) -> Invite | None:
    return db.scalar(
        select(Invite)
        .where(
            Invite.email == email,
            Invite.accepted_at.is_(None),
            Invite.revoked_at.is_(None),
            Invite.expires_at > utcnow(),
        )
        .order_by(Invite.created_at.desc())
    )


def list_people(db: Session) -> tuple[list[User], list[Invite]]:
    users = list(db.scalars(select(User).order_by(User.created_at)))
    invites = list(
        db.scalars(
            select(Invite)
            .where(Invite.accepted_at.is_(None), Invite.revoked_at.is_(None), Invite.expires_at > utcnow())
            .order_by(Invite.created_at)
        )
    )
    return users, invites


def invite(db: Session, *, actor: User, email: str, role: Role) -> Invite:
    email = normalise_email(email)
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise IdentityError("exists", "This person already has an account; change their role instead.")
    old = pending_invite(db, email)
    if old is not None:
        old.revoked_at = utcnow()
    inv = Invite(
        email=email,
        role=role,
        expires_at=utcnow() + timedelta(days=get_settings().invite_days),
        invited_by=actor.id,
    )
    db.add(inv)
    db.flush()
    record(
        db,
        "invite.created",
        actor=actor,
        subject_type="invite",
        subject_id=inv.id,
        data={"email": email, "role": role.value},
    )
    return inv


def revoke_invite(db: Session, *, actor: User, invite_id: uuid.UUID) -> None:
    inv = db.get(Invite, invite_id)
    if inv is None or inv.accepted_at is not None or inv.revoked_at is not None:
        raise IdentityError("not_found", "No pending invite with that id.")
    inv.revoked_at = utcnow()
    record(
        db, "invite.revoked", actor=actor, subject_type="invite", subject_id=inv.id, data={"email": inv.email}
    )


def _active_owners(db: Session) -> int:
    return int(
        db.scalar(select(func.count()).where(User.role == Role.owner, User.status == UserStatus.active)) or 0
    )


def update_person(
    db: Session, *, actor: User, user_id: uuid.UUID, role: Role | None, status: UserStatus | None
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise IdentityError("not_found", "No such person.")
    if status == UserStatus.invited:
        raise IdentityError("bad_status", "Status can only be active or disabled.")
    removes_owner = (
        user.role == Role.owner
        and user.status == UserStatus.active
        and ((role is not None and role != Role.owner) or status == UserStatus.disabled)
    )
    if removes_owner and _active_owners(db) <= 1:
        raise IdentityError("last_owner", "The team needs at least one active Owner.")
    if role is not None and role != user.role:
        record(
            db,
            "user.role_changed",
            actor=actor,
            subject_type="user",
            subject_id=user.id,
            data={"email": user.email, "from": user.role.value, "to": role.value},
        )
        user.role = role
    if status is not None and status != user.status:
        user.status = status
        if status == UserStatus.disabled:
            revoke_sessions(db, user)
        record(
            db,
            f"user.{'disabled' if status == UserStatus.disabled else 'enabled'}",
            actor=actor,
            subject_type="user",
            subject_id=user.id,
            data={"email": user.email},
        )
    return user


def revoke_person_sessions(db: Session, *, actor: User, user_id: uuid.UUID) -> int:
    user = db.get(User, user_id)
    if user is None:
        raise IdentityError("not_found", "No such person.")
    n = revoke_sessions(db, user)
    record(
        db,
        "user.sessions_revoked",
        actor=actor,
        subject_type="user",
        subject_id=user.id,
        data={"email": user.email, "count": n},
    )
    return n


# ---------------------------------------------------------------- team settings


def get_team_settings(db: Session) -> TeamSettings:
    ts = db.scalar(select(TeamSettings).order_by(TeamSettings.created_at).limit(1))
    if ts is None:  # the migration seeds one row; this covers a hand-cleared table
        ts = TeamSettings(approval_rule_enabled=True)
        db.add(ts)
        db.flush()
    return ts


def set_monthly_cap(db: Session, *, actor: User, cap_inr: int) -> TeamSettings:
    ts = get_team_settings(db)
    if ts.monthly_cap_inr != cap_inr:
        record(
            db,
            "settings.monthly_cap",
            actor=actor,
            subject_type="team_settings",
            subject_id=ts.id,
            data={"from": ts.monthly_cap_inr, "to": cap_inr},
        )
        ts.monthly_cap_inr = cap_inr
    return ts


def set_approval_rule(db: Session, *, actor: User, enabled: bool) -> TeamSettings:
    ts = get_team_settings(db)
    if ts.approval_rule_enabled != enabled:
        ts.approval_rule_enabled = enabled
        record(
            db,
            "settings.approval_rule",
            actor=actor,
            subject_type="team_settings",
            subject_id=ts.id,
            data={"enabled": enabled},
        )
    return ts
