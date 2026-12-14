"""Google sign-in (OpenID Connect, authorization-code flow with PKCE). docs/03 §14.

The backend runs the whole flow: it builds the authorization URL, exchanges the code with Google
server-side, and verifies the ID token's signature, issuer, audience, expiry and nonce.
Tests swap the HTTP transport for a fake Google; nothing here calls the network in `make test`."""

from __future__ import annotations

import base64
import hashlib
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 (a URL, not a password)
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
SCOPES = "openid email profile"
JWKS_TTL_SECONDS = 3600


class GoogleError(Exception):
    """Google refused or returned something we can't trust. The message is safe to log."""


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str
    email_verified: bool
    name: str | None
    picture: str | None


def pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


class GoogleOIDC:
    def __init__(self, client_id: str, client_secret: str, transport: httpx.BaseTransport | None = None):
        self.client_id = client_id
        self._secret = client_secret
        self._http = httpx.Client(transport=transport, timeout=10.0)
        self._jwks: tuple[float, dict[str, Any]] | None = None

    def authorization_url(self, *, redirect_uri: str, state: str, nonce: str, verifier: str) -> str:
        query = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPES,
            "state": state,
            "nonce": nonce,
            "code_challenge": pkce_challenge(verifier),
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        return f"{AUTH_URL}?{urlencode(query)}"

    def exchange(self, *, code: str, redirect_uri: str, verifier: str, nonce: str) -> GoogleIdentity:
        try:
            r = self._http.post(
                TOKEN_URL,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "client_id": self.client_id,
                    "client_secret": self._secret,
                    "code_verifier": verifier,
                },
            )
        except httpx.HTTPError as e:
            raise GoogleError(f"token request failed: {type(e).__name__}") from e
        if r.status_code != 200:
            raise GoogleError(f"token request refused: HTTP {r.status_code}")
        id_token = r.json().get("id_token")
        if not isinstance(id_token, str):
            raise GoogleError("no id_token in Google's reply")
        return self.verify(id_token, nonce=nonce)

    def verify(self, id_token: str, *, nonce: str) -> GoogleIdentity:
        try:
            kid = jwt.get_unverified_header(id_token).get("kid")
            key = self._signing_key(kid)
            claims: dict[str, Any] = jwt.decode(
                id_token,
                key=key,
                algorithms=["RS256"],
                audience=self.client_id,
                issuer=ISSUERS,
                leeway=60,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError as e:
            raise GoogleError(f"ID token rejected: {type(e).__name__}") from e
        if claims.get("nonce") != nonce:
            raise GoogleError("ID token nonce does not match")
        email = claims.get("email")
        if not isinstance(email, str) or "@" not in email:
            raise GoogleError("ID token has no email")
        return GoogleIdentity(
            sub=str(claims["sub"]),
            email=email.strip().lower(),
            email_verified=claims.get("email_verified") is True,
            name=claims.get("name"),
            picture=claims.get("picture"),
        )

    def _signing_key(self, kid: str | None) -> Any:
        for refresh in (False, True):
            jwks = self._key_set(force=refresh)
            for jwk in jwks.get("keys", []):
                if jwk.get("kid") == kid:
                    return jwt.PyJWK(jwk).key
        raise GoogleError("ID token signed with an unknown key")

    def _key_set(self, *, force: bool) -> dict[str, Any]:
        now = time.monotonic()
        if not force and self._jwks and now - self._jwks[0] < JWKS_TTL_SECONDS:
            return self._jwks[1]
        try:
            r = self._http.get(JWKS_URL)
            r.raise_for_status()
            body: dict[str, Any] = r.json()
        except httpx.HTTPError as e:
            raise GoogleError(f"could not fetch Google's signing keys: {type(e).__name__}") from e
        self._jwks = (now, body)
        return body
