"""AP2 v0.2 imitation: plain JWT (ES256), no SD-JWT. The README states it is an imitation."""

from __future__ import annotations

import hashlib
import time
from typing import Any

import jwt

from daraji_backend.ap2 import keys

ALG = "ES256"


class SignatureError(Exception):
    pass


def sha256_hex(data: str | bytes) -> str:
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def checkout_hash(checkout_jwt: str) -> str:
    return sha256_hex(checkout_jwt)


def sign(signer: str, claims: dict[str, Any], ttl_seconds: int | None = None) -> str:
    now = int(time.time())
    payload = {"iss": signer, "iat": now, **claims}
    if ttl_seconds is not None:
        payload["exp"] = now + ttl_seconds
    return jwt.encode(payload, keys.private_key(signer), algorithm=ALG, headers={"kid": signer})


def verify(token: str, expected_signer: str, *, verify_exp: bool = True) -> dict[str, Any]:
    """Signature + expiry. P4 rejects an expired checkout."""
    if expected_signer not in keys.KEY_NAMES:
        raise SignatureError(f"unknown signer {expected_signer!r}")
    try:
        claims = jwt.decode(
            token,
            keys.public_key(expected_signer),
            algorithms=[ALG],
            options={"verify_exp": verify_exp, "require": ["iss", "iat"]},
        )
    except jwt.PyJWTError as exc:
        raise SignatureError(f"{expected_signer}: {exc}") from exc
    if claims.get("iss") != expected_signer:
        raise SignatureError(f"iss={claims.get('iss')}, expected {expected_signer}")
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


def sign_payment_mandate(checkout_jwt: str, amount: float, currency: str, payee: str) -> str:
    return sign(
        "agent",
        {
            "type": "payment_mandate",
            "checkout_hash": checkout_hash(checkout_jwt),
            "amount": round(amount, 2),
            "currency": currency,
            "payee": payee,
            "mode": "human_not_present",
        },
    )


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
