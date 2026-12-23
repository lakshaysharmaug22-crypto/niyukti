"""Sign-in for machines and reviewers: OAuth client credentials, short-lived signed tokens.

A real deployment would point at the customer's own identity provider. The tool server only needs an
issuer address and its public key, so swapping this one out changes no other file.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from mcp.server.auth.provider import AccessToken

from .core import APPROVE, MANAGE, WRITE, Principal

TOKEN_LIFE = 15 * 60


@dataclass(frozen=True)
class Client:
    name: str
    secret_hash: str
    scopes: frozenset[str]

    @classmethod
    def new(cls, name: str, scopes: set[str]) -> tuple[Client, str]:
        secret = secrets.token_urlsafe(32)
        return cls(name, hashlib.sha256(secret.encode()).hexdigest(), frozenset(scopes)), secret


class Issuer:
    def __init__(self, url: str, audience: str, clients: list[Client], clock: Callable[[], float] = time.time) -> None:
        for c in clients:
            companies = {s.split(":")[0] for s in c.scopes}
            if any(f"{x}:{WRITE}" in c.scopes and {f"{x}:{APPROVE}", f"{x}:{MANAGE}"} & c.scopes for x in companies):
                raise ValueError(f"{c.name} may not both act and approve")
        self.url, self.audience, self.clock = url, audience, clock
        self.clients = {c.name: c for c in clients}
        self.key = ec.generate_private_key(ec.SECP256R1())

    def token(self, name: str, secret: str, scope: str = "") -> dict | None:
        """None for any failure, so a caller cannot tell a wrong name from a wrong secret."""
        client = self.clients.get(name)
        given = hashlib.sha256(secret.encode()).hexdigest()
        if not hmac.compare_digest(given, client.secret_hash if client else "0" * 64) or client is None:
            return None
        asked = set(scope.split()) or set(client.scopes)
        granted = " ".join(sorted(asked & client.scopes))
        now = int(self.clock())
        claims = {"iss": self.url, "aud": self.audience, "sub": name, "scope": granted, "iat": now, "exp": now + TOKEN_LIFE}
        body = jwt.encode(claims | {"jti": secrets.token_hex(8)}, self.key, algorithm="ES256")
        return {"access_token": body, "token_type": "Bearer", "expires_in": TOKEN_LIFE, "scope": granted}

    def metadata(self) -> dict:
        return {
            "issuer": self.url,
            "token_endpoint": f"{self.url}/token",
            "grant_types_supported": ["client_credentials"],
            "response_types_supported": [],
            "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"],
            "scopes_supported": sorted({s for c in self.clients.values() for s in c.scopes}),
        }


class Verifier:
    """Checks signature, issuer, audience and expiry. Anything wrong is simply not a token."""

    def __init__(self, issuer: Issuer) -> None:
        self.issuer, self.public = issuer, issuer.key.public_key()

    async def verify_token(self, token: str) -> AccessToken | None:
        return self.read(token)

    def read(self, token: str) -> AccessToken | None:
        try:
            c = jwt.decode(
                token,
                self.public,
                algorithms=["ES256"],
                audience=self.issuer.audience,
                issuer=self.issuer.url,
                options={"require": ["exp", "aud", "iss", "sub"], "verify_exp": False, "verify_iat": False},
            )
        except jwt.PyJWTError:
            return None
        if c["exp"] <= self.issuer.clock():
            return None
        return AccessToken(
            token=token, client_id=c["sub"], scopes=c["scope"].split(), expires_at=c["exp"], resource=c["aud"], subject=c["sub"]
        )


def principal(token: AccessToken) -> Principal:
    return Principal(token.client_id, frozenset(token.scopes))
