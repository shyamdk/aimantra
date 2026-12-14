"""A fake Google for tests: its own RSA key, key set and token endpoint (no network)."""

from __future__ import annotations

import json
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from aimantra.identity.google import JWKS_URL, TOKEN_URL, GoogleOIDC, pkce_challenge

CLIENT_ID = "test-client.apps.googleusercontent.com"
KID = "test-key"


class FakeGoogle:
    def __init__(self) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.codes: dict[str, dict[str, Any]] = {}  # code -> claims and the PKCE challenge expected
        self.token_requests: list[dict[str, list[str]]] = []
        self.client = GoogleOIDC(CLIENT_ID, "test-secret", transport=httpx.MockTransport(self._handle))

    def jwks(self) -> dict[str, Any]:
        jwk = json.loads(RSAAlgorithm.to_jwk(self.key.public_key()))
        jwk.update(kid=KID, alg="RS256", use="sig")
        return {"keys": [jwk]}

    def id_token(self, claims: dict[str, Any], *, key: Any = None, kid: str = KID) -> str:
        now = int(time.time())
        body = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "iat": now, "exp": now + 600} | claims
        return jwt.encode(body, key or self.key, algorithm="RS256", headers={"kid": kid})

    def approve(self, auth_url: str, *, code: str = "good-code", **claims: Any) -> tuple[str, str]:
        """The person picks an account on Google: remember what the token endpoint will return."""
        q = {k: v[0] for k, v in parse_qs(urlparse(auth_url).query).items()}
        self.codes[code] = {
            "challenge": q["code_challenge"],
            "redirect_uri": q["redirect_uri"],
            "claims": {"nonce": q["nonce"], "email_verified": True} | claims,
        }
        return code, q["state"]

    def _handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == JWKS_URL:
            return httpx.Response(200, json=self.jwks())
        if url == TOKEN_URL:
            form = parse_qs(request.content.decode())
            self.token_requests.append(form)
            entry = self.codes.pop(form["code"][0], None)
            ok = (
                entry is not None
                and pkce_challenge(form["code_verifier"][0]) == entry["challenge"]
                and form["redirect_uri"][0] == entry["redirect_uri"]
                and form["client_id"][0] == CLIENT_ID
            )
            if not ok or entry is None:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"id_token": self.id_token(entry["claims"]), "access_token": "x"})
        return httpx.Response(404)
