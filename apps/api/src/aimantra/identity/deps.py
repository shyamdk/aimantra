"""Request-level checks: who is signed in, may they do this, and is the request from our own pages.

Every endpoint other than the health checks and the sign-in steps listed in PUBLIC_PATHS declares
exactly one permission with `Depends(require(Permission.x))`; a test enforces that."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from aimantra.core.config import get_settings
from aimantra.core.db import get_session
from aimantra.identity.google import GoogleOIDC
from aimantra.identity.permissions import Permission, allowed
from aimantra.identity.service import Current, session_user
from aimantra.identity.tokens import csrf_for, same

SESSION_COOKIE = "am_session"
CSRF_HEADER = "x-csrf-token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# Sign-in steps reachable without a session (besides /health/*). Kept short and tested.
PUBLIC_PATHS = frozenset(
    {
        "/api/auth/google/start",
        "/api/auth/google/callback",
        "/api/auth/link/{token}",
    }
)

DB = Annotated[Session, Depends(get_session)]


# ---------------------------------------------------------------- where the request came from


@dataclass(frozen=True)
class Origin:
    url: str  # e.g. https://studio.aimantra.net

    @property
    def secure(self) -> bool:
        return self.url.startswith("https://")


def request_origin(request: Request) -> Origin | None:
    """The site address the browser used, as passed on by the web app's proxy. Only addresses in
    PUBLIC_ORIGINS are accepted, so a forged header can't point Google's redirect elsewhere."""
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    candidate = f"{proto.split(',')[0].strip()}://{host.split(',')[0].strip()}".rstrip("/")
    return Origin(candidate) if candidate in get_settings().origins else None


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()[:64]
    return request.client.host if request.client else "unknown"


# ---------------------------------------------------------------- Google client (overridden in tests)


@lru_cache
def _google() -> GoogleOIDC:
    s = get_settings()
    return GoogleOIDC(s.google_client_id, s.google_client_secret.get_secret_value())


def get_google() -> GoogleOIDC:
    if not get_settings().google_configured:
        raise HTTPException(
            503, "Google sign-in isn't configured: set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET."
        )
    return _google()


# ---------------------------------------------------------------- rate limit (one API process)


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, per_minute: int) -> None:
        now = time.monotonic()
        q = self._hits[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= per_minute:
            raise HTTPException(429, "Too many sign-in attempts. Wait a minute and try again.")
        q.append(now)

    def reset(self) -> None:
        self._hits.clear()


signin_limiter = RateLimiter()


def signin_rate_limit(request: Request) -> None:
    signin_limiter.check(client_ip(request), get_settings().signin_rate_per_minute)


# ---------------------------------------------------------------- sessions, CSRF and permissions


def current(request: Request, db: DB) -> Current:
    token = request.cookies.get(SESSION_COOKIE)
    cur = session_user(db, token) if token else None
    if cur is None:
        raise HTTPException(401, "Sign in first.")
    if request.method not in SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER, "")
        if not sent or not same(sent, csrf_for(token or "")):
            raise HTTPException(403, "Missing or wrong CSRF token. Reload the page and try again.")
        origin = request.headers.get("origin")
        if origin and origin.rstrip("/") not in get_settings().origins:
            raise HTTPException(403, "Request from an unknown site.")
    request.state.user_id = cur.user.id
    return cur


def require(permission: Permission) -> Callable[..., Current]:
    def dependency(cur: Annotated[Current, Depends(current)]) -> Current:
        if not allowed(cur.user.role, permission):
            raise HTTPException(403, "Your role can't do this.")
        return cur

    dependency.permission = permission  # type: ignore[attr-defined]  # read by the route-coverage test
    dependency.__name__ = f"require_{permission.name}"
    return dependency
