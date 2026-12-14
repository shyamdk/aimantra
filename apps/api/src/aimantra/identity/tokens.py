"""Random tokens. Only their hashes are stored; the CSRF token is derived from the session token."""

from __future__ import annotations

import hashlib
import hmac
import secrets


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_for(session_token: str) -> str:
    """Bound to the session: a page that can't read the session cookie can't compute it."""
    return hmac.new(session_token.encode(), b"aimantra-csrf", hashlib.sha256).hexdigest()


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
