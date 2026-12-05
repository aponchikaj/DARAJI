"""Supabase Auth access tokens -> the signed-in user, as FastAPI dependencies.

The browser signs in with Supabase (publishable key) and sends `Authorization: Bearer <access_token>`.
The backend verifies the token itself: ES256 against the project's public JWKS
({SUPABASE_URL}/auth/v1/.well-known/jwks.json, cached), `aud` (SUPABASE_JWT_AUDIENCE), `iss`
({SUPABASE_URL}/auth/v1), `exp`. The user id is `sub`.

The role comes from profiles.role in our database, never from the token (users can edit their own
user_metadata). The first authenticated call creates the profile.

The key source is injectable (TokenVerifier(key_for=...)): tests use a local ES256 key and no network.
The app keeps its verifier in app.state.token_verifier.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request

from daraji_backend.config import Settings
from daraji_backend.users.repo import UsersRepo

log = logging.getLogger("daraji.auth")
ALGORITHMS = ("ES256",)  # Supabase asymmetric signing keys; HS256 (a shared secret) is never accepted
LEEWAY_S = 10  # clock skew allowed on exp/iat
MAX_TOKEN_CHARS = 8192


class InvalidToken(Exception):
    """Missing, malformed, expired, wrong audience/issuer or bad signature. Never carries the token."""


class AuthUnavailable(Exception):
    """The JWKS could not be fetched: we cannot tell whether the token is good."""


@dataclass(frozen=True)
class AuthUser:
    user_id: UUID
    email: str | None
    role: str  # from profiles.role
    profile: dict = field(repr=False, compare=False)


class TokenVerifier:
    def __init__(
        self,
        key_for: Callable[[str], Any],
        issuer: str,
        audience: str,
        algorithms: tuple[str, ...] = ALGORITHMS,
        leeway: float = LEEWAY_S,
    ):
        self.key_for, self.issuer, self.audience = key_for, issuer, audience
        self.algorithms, self.leeway = algorithms, leeway

    def verify(self, token: str) -> dict:
        """The verified claims. Raises InvalidToken or AuthUnavailable."""
        if not token or len(token) > MAX_TOKEN_CHARS:
            raise InvalidToken("bad token")
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise InvalidToken("malformed token") from exc
        if header.get("alg") not in self.algorithms:
            raise InvalidToken("algorithm not allowed")
        try:
            key = self.key_for(token)
        except jwt.PyJWKClientConnectionError as exc:
            raise AuthUnavailable("signing keys unavailable") from exc
        except jwt.PyJWTError as exc:  # unknown kid, bad JWKS
            raise InvalidToken("no signing key for this token") from exc
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=list(self.algorithms),
                audience=self.audience,
                issuer=self.issuer,
                leeway=self.leeway,
                options={"require": ["exp", "sub", "aud", "iss"]},
            )
        except jwt.PyJWTError as exc:
            raise InvalidToken(type(exc).__name__) from exc
        try:
            UUID(str(claims["sub"]))
        except ValueError as exc:
            raise InvalidToken("sub is not a uuid") from exc
        return claims


JWKS_TIMEOUT_S = 5.0
JWKS_RETRY_AFTER_FAILURE_S = 30.0  # after a failed fetch, no new network attempt for this long
JWKS_MAX_STALE_S = 6 * 3600.0  # a key set we fetched before is still trusted this long while Supabase is down


class ResilientJWKClient(jwt.PyJWKClient):
    """PyJWKClient that follows key revocation and rides out a JWKS outage.

    The key set is re-read every `lifespan` seconds (no per-kid cache that never expires: a key Supabase removed
    stops verifying). A failed fetch serves the last good key set (up to JWKS_MAX_STALE_S old) and starts a
    back-off: no network attempt for JWKS_RETRY_AFTER_FAILURE_S. Plain PyJWKClient retries on every request
    while the endpoint is down (each attempt up to JWKS_TIMEOUT_S, under the client's lock) and answers 503.
    With no good set at all it still raises (AuthUnavailable -> 503).
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._last_good: dict | None = None
        self._last_good_at = 0.0
        self._retry_at = 0.0
        self.network_fetches = 0  # connection attempts (tests, logs)

    def fetch_data(self):
        now = time.monotonic()
        if now >= self._retry_at:
            self.network_fetches += 1
            try:
                data = super().fetch_data()
            except jwt.PyJWKClientConnectionError:
                self._retry_at = time.monotonic() + JWKS_RETRY_AFTER_FAILURE_S
                log.warning("JWKS fetch failed; next attempt in %.0f s", JWKS_RETRY_AFTER_FAILURE_S)
            else:
                self._last_good, self._last_good_at, self._retry_at = data, time.monotonic(), 0.0
                return data
        if self._last_good is not None and now - self._last_good_at <= JWKS_MAX_STALE_S:
            return self._last_good  # stale but known keys: signed-in users keep working
        raise jwt.PyJWKClientConnectionError("JWKS unavailable")


def _make_jwks_client(url: str, lifespan: float) -> jwt.PyJWKClient:
    return ResilientJWKClient(url, cache_keys=False, cache_jwk_set=True, lifespan=lifespan, timeout=JWKS_TIMEOUT_S)


@lru_cache(maxsize=4)
def _jwks_client(url: str, lifespan: float) -> jwt.PyJWKClient:
    """One cached client per JWKS URL: keys are fetched once and reused for `lifespan` seconds."""
    return _make_jwks_client(url, lifespan)


def jwks_verifier(s: Settings) -> TokenVerifier:
    client = _jwks_client(s.supabase_jwks_url, s.SUPABASE_JWKS_CACHE_SECONDS)
    return TokenVerifier(
        lambda token: client.get_signing_key_from_jwt(token).key,
        issuer=s.supabase_jwt_issuer,
        audience=s.SUPABASE_JWT_AUDIENCE,
    )


def static_key_verifier(public_key: Any, issuer: str, audience: str = "authenticated") -> TokenVerifier:
    """One fixed public key (tests, or a pinned key)."""
    return TokenVerifier(lambda _token: public_key, issuer=issuer, audience=audience)


# --- dependencies ----------------------------------------------------------------------------------

UNAUTHORIZED = "ავტორიზაცია საჭიროა"
FORBIDDEN = "ამ მოქმედებისთვის ოპერატორის უფლება საჭიროა"
ACCOUNT_CLOSED = "ანგარიში დახურულია"


def _bearer(request: Request) -> str | None:
    value = request.headers.get("authorization")
    if value is None:
        return None
    scheme, _, token = value.partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else ""


def _unauthorized() -> HTTPException:
    return HTTPException(401, UNAUTHORIZED, headers={"WWW-Authenticate": "Bearer"})


async def _authenticate(request: Request, token: str) -> AuthUser:
    verifier: TokenVerifier = request.app.state.token_verifier
    try:
        claims = await asyncio.to_thread(verifier.verify, token)  # a JWKS refresh is a blocking HTTP call
    except InvalidToken as exc:
        log.info("rejected access token: %s", exc)
        raise _unauthorized() from exc
    except AuthUnavailable as exc:
        log.warning("auth unavailable: %s", exc)
        raise HTTPException(503, "ავტორიზაციის სერვისი მიუწვდომელია") from exc
    service = request.app.state.service
    meta = claims.get("user_metadata") if isinstance(claims.get("user_metadata"), dict) else {}
    profile = UsersRepo(service.db).ensure_profile(
        UUID(str(claims["sub"])),
        claims.get("email") if isinstance(claims.get("email"), str) else None,
        meta.get("full_name") if isinstance(meta.get("full_name"), str) else None,
        meta.get("locale") if isinstance(meta.get("locale"), str) else None,
    )
    if profile["deleted_at"] is not None:
        raise HTTPException(403, ACCOUNT_CLOSED)
    return AuthUser(user_id=profile["user_id"], email=profile["email"], role=profile["role"], profile=profile)


async def current_user(request: Request) -> AuthUser:
    """401 when the Bearer token is missing or invalid."""
    token = _bearer(request)
    if not token:
        raise _unauthorized()
    return await _authenticate(request, token)


async def optional_user(request: Request) -> AuthUser | None:
    """The user when a valid Bearer token is sent; otherwise None (anonymous).

    Lenient on purpose: an expired or bad token on an endpoint that works anonymously (chat, mandates, contact)
    must not break the anonymous demo flow, so it is treated as anonymous rather than 401.
    """
    token = _bearer(request)
    if not token:
        return None
    try:
        return await _authenticate(request, token)
    except HTTPException:
        return None


async def require_operator(user: AuthUser = Depends(current_user)) -> AuthUser:
    """403 unless profiles.role = operator (the database decides, not the token)."""
    if user.role != "operator":
        raise HTTPException(403, FORBIDDEN)
    return user
