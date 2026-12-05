"""AP2 v0.2 imitation: plain JWT (ES256), no SD-JWT. The README states it is an imitation."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from typing import Any

import jwt

from daraji_backend.ap2 import keys

ALG = "ES256"
MERCHANT_PREFIX = "merchant_"
CHECKOUT_MAX_TTL_S = 3600  # a merchant may not mint a checkout that stays payable longer than this


class SignatureError(Exception):
    pass


class ReplayError(SignatureError):
    """A single-use token (jti) was presented twice, or carries no jti."""


class JtiRegistry:
    """In-memory single-use registry (imitation: lost on restart, per process)."""

    def __init__(self) -> None:
        self._seen: set[str] = set()
        self._lock = threading.Lock()

    def consume(self, jti: str) -> bool:
        """True the first time, False on reuse."""
        with self._lock:
            if jti in self._seen:
                return False
            self._seen.add(jti)
            return True

    def clear(self) -> None:
        with self._lock:
            self._seen.clear()


registry = JtiRegistry()


def sha256_hex(data: str | bytes) -> str:
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def checkout_hash(checkout_jwt: str) -> str:
    return sha256_hex(checkout_jwt)


def sign(signer: str, claims: dict[str, Any], ttl_seconds: int | None = None) -> str:
    now = int(time.time())
    payload = {"iss": signer, "iat": now, **claims, "jti": secrets.token_urlsafe(16)}
    if ttl_seconds is not None:
        payload["exp"] = now + ttl_seconds
    return jwt.encode(payload, keys.private_key(signer), algorithm=ALG, headers={"kid": signer})


def verify(
    token: str, expected_signer: str, *, verify_exp: bool = True, require: tuple[str, ...] = ()
) -> dict[str, Any]:
    """Signature + expiry. P4 rejects an expired checkout."""
    if expected_signer not in keys.KEY_NAMES:
        raise SignatureError(f"unknown signer {expected_signer!r}")
    try:
        claims = jwt.decode(
            token,
            keys.public_key(expected_signer),
            algorithms=[ALG],
            options={"verify_exp": verify_exp, "require": ["iss", "iat", *require]},
        )
    except jwt.PyJWTError as exc:
        raise SignatureError(f"{expected_signer}: {exc}") from exc
    if claims.get("iss") != expected_signer:
        raise SignatureError(f"iss={claims.get('iss')}, expected {expected_signer}")
    return claims


def checkout_signer(unverified: dict[str, Any]) -> str:
    """The merchant key a checkout names. Only merchant keys may sign a checkout: never user, agent or payments."""
    signer = unverified.get("merchant_id")
    if not isinstance(signer, str) or not signer.startswith(MERCHANT_PREFIX) or signer not in keys.KEY_NAMES:
        raise SignatureError("checkout signer is not a known merchant key")
    return signer


def verify_checkout(token: str) -> dict[str, Any]:
    """P4: merchant key named in the token, type checkout, exp present, not expired, lifetime capped.

    Without a required exp a merchant could mint a checkout that never expires; without the cap one valid for years.
    """
    try:
        unverified = jwt.decode(token, options={"verify_signature": False})
    except jwt.PyJWTError as exc:
        raise SignatureError(f"checkout: {exc}") from exc
    claims = verify(token, checkout_signer(unverified), require=("exp",))
    if claims.get("type") != "checkout":
        raise SignatureError("checkout: token type is not checkout")
    lifetime = claims["exp"] - claims["iat"]
    if not isinstance(lifetime, int | float) or lifetime > CHECKOUT_MAX_TTL_S:
        raise SignatureError(f"checkout: lifetime over {CHECKOUT_MAX_TTL_S} s")
    return claims


def agent_key_thumbprint() -> str:
    return sha256_hex(keys.public_pem("agent"))[:32]


# --- the four objects --------------------------------------------------------


def sign_open_mandate(mandate_id: str, terms: dict, exp_seconds: int) -> str:
    """Signed by the user when confirming in the UI. cnf binds the agent key."""
    return sign(
        "user",
        {
            "type": "open_mandate",
            "mandate_id": mandate_id,
            **terms,
            "cnf": {"kid": "agent", "thumb": agent_key_thumbprint()},
        },
        ttl_seconds=exp_seconds,
    )


def sign_checkout_mandate(checkout_jwt: str, open_mandate_jwt: str) -> str:
    return sign(
        "agent",
        {
            "type": "checkout_mandate",
            "checkout_hash": checkout_hash(checkout_jwt),
            "open_mandate_hash": sha256_hex(open_mandate_jwt),
        },
    )


def sign_payment_mandate(
    checkout_jwt: str, amount: float, currency: str, payee: str, *, human_present: bool = False
) -> str:
    return sign(
        "agent",
        {
            "type": "payment_mandate",
            "checkout_hash": checkout_hash(checkout_jwt),
            "amount": round(amount, 2),
            "currency": currency,
            "payee": payee,
            "mode": "human_present" if human_present else "human_not_present",
        },
    )


def consume_payment_mandate(token: str) -> dict[str, Any]:
    """Verify a payment mandate and mark its jti used. A second call with the same token raises ReplayError.

    Read-only checks (verify_bundle) must not call this; only the act of spending a mandate does.
    """
    claims = verify(token, "agent", verify_exp=False)
    if claims.get("type") != "payment_mandate":
        raise SignatureError("not a payment mandate")
    jti = claims.get("jti")
    if not jti:
        raise ReplayError("payment mandate has no jti (legacy token), cannot be consumed")
    if not registry.consume(jti):
        raise ReplayError(f"payment mandate jti {jti} already consumed")
    return claims


def sign_receipt(
    reference: str, pay_id: str | None, status: str, amount: float | None, action: str, result_code: str | None = None
) -> str:
    return sign(
        "payments",
        {
            "type": "payment_receipt",
            "reference": reference,
            "tbc_pay_id": pay_id,
            "status": status,
            "amount": amount,
            "action": action,
            "result_code": result_code,
        },
    )


def extra_field(checkout_jwt: str) -> str:
    """TBC `extra`: up to 25 ANSI characters, no Georgian letters."""
    return f"AP2 {checkout_hash(checkout_jwt)[:12]}"
