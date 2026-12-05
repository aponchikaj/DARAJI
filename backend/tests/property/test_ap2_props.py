"""Property tests for ap2/mandates: sign/verify round trip, byte tampering, checkout signer restrictions."""

from __future__ import annotations

import math

import pytest

from daraji_backend.ap2 import keys, mandates
from daraji_backend.ap2.mandates import SignatureError

from .gen import Gen, cases

RESERVED = {"iss", "iat", "jti", "exp", "nbf", "aud", "sub"}
B64URL = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
NON_MERCHANT = [k for k in keys.KEY_NAMES if not k.startswith("merchant_")]
MERCHANTS = [k for k in keys.KEY_NAMES if k.startswith("merchant_")]


def gen_value(g: Gen, depth: int = 0):
    r = g.random()
    if depth < 2 and r < 0.12:
        return [gen_value(g, depth + 1) for _ in range(g.randint(0, 3))]
    if depth < 2 and r < 0.22:
        return gen_claims(g, depth + 1)
    return g.choice(
        [
            g.text(20),
            g.randint(-(10**12), 10**12),
            g.uniform(-1e6, 1e6),
            g.choice([True, False, None, 0, -0.0, 1e-300, 1.7976931348623157e308]),
            g.word(),
        ]
    )


def gen_claims(g: Gen, depth: int = 0) -> dict:
    out = {}
    for _ in range(g.randint(0, 6)):
        k = g.choice([g.word(), g.text(8), "type", "amount", "merchant_id", "ა"])
        if depth == 0 and k in RESERVED:
            continue
        out[k] = gen_value(g, depth)
    return out


def test_sign_verify_round_trip():
    for g in cases(1500, "ap2-roundtrip"):
        signer = g.choice(keys.KEY_NAMES)
        claims = gen_claims(g)
        token = mandates.sign(signer, claims)
        got = mandates.verify(token, signer)
        assert got["iss"] == signer and isinstance(got["jti"], str) and isinstance(got["iat"], int), g.seed_str
        for k, v in claims.items():
            assert got[k] == v or (isinstance(v, float) and math.isnan(v)), (g.seed_str, k, v, got[k])
        other = g.choice([k for k in keys.KEY_NAMES if k != signer])
        with pytest.raises(SignatureError):
            mandates.verify(token, other)  # another key never verifies it


def _tamper(g: Gen, token: str) -> str:
    i = g.randrange(len(token))
    mode = g.random()
    if mode < 0.7:  # substitute one byte
        pool = B64URL if g.random() < 0.8 else ".=+/ !\x00ა"
        c = g.choice([ch for ch in pool if ch != token[i]])
        return token[:i] + c + token[i + 1 :]
    if mode < 0.85:  # insert one byte
        return token[:i] + g.choice(B64URL + ".=!") + token[i:]
    return token[:i] + token[i + 1 :]  # delete one byte


def test_any_single_byte_tamper_fails_verification():
    for g in cases(3000, "ap2-tamper"):
        signer = g.choice(keys.KEY_NAMES)
        token = mandates.sign(signer, gen_claims(g), ttl_seconds=g.choice([None, 600]))
        bad = _tamper(g, token)
        assert bad != token
        with pytest.raises(SignatureError):
            mandates.verify(bad, signer)
            raise AssertionError((g.seed_str, token, bad))


def test_tampered_checkout_tokens_are_rejected():
    for g in cases(1000, "ap2-tamper-co"):
        m = g.choice(MERCHANTS)
        token = mandates.sign(m, {"type": "checkout", "merchant_id": m, "total": 10.0}, ttl_seconds=600)
        assert mandates.verify_checkout(token)["merchant_id"] == m
        with pytest.raises(SignatureError):
            mandates.verify_checkout(_tamper(g, token))
            raise AssertionError(g.seed_str)


def test_verify_checkout_rejects_non_merchant_signers():
    for g in cases(1000, "ap2-signer"):
        signer = g.choice(NON_MERCHANT)
        named = g.choice([signer, *MERCHANTS, *NON_MERCHANT, "merchant_z", "merchant_", g.word(), None, 5, ["x"]])
        claims = {"type": "checkout", "merchant_id": named, "total": g.money()} | gen_claims(g)
        claims["type"], claims["merchant_id"] = "checkout", named
        token = mandates.sign(signer, claims, ttl_seconds=g.choice([60, 600, 3600]))
        with pytest.raises(SignatureError):
            mandates.verify_checkout(token)
            raise AssertionError((g.seed_str, signer, named))


def test_verify_checkout_requires_type_exp_and_capped_lifetime():
    for g in cases(600, "ap2-checkout-shape"):
        m = g.choice(MERCHANTS)
        kind = g.choice(["checkout", "open_mandate", "payment_mandate", None, "Checkout"])
        ttl = g.choice([None, 1, 600, 3600, 3601, 10**6])
        claims = {"merchant_id": m, "total": 1.0} | ({"type": kind} if kind else {})
        token = mandates.sign(m, claims, ttl_seconds=ttl)
        ok = kind == "checkout" and ttl is not None and ttl <= mandates.CHECKOUT_MAX_TTL_S
        if ok:
            assert mandates.verify_checkout(token)["merchant_id"] == m, g.seed_str
        else:
            with pytest.raises(SignatureError):
                mandates.verify_checkout(token)
                raise AssertionError((g.seed_str, kind, ttl))


def test_verify_never_raises_anything_but_signature_error():
    for g in cases(1500, "ap2-garbage"):
        token = g.choice([g.text(80), ".".join(g.word(B64URL, 0, 40) for _ in range(g.randint(1, 5))), ""])
        signer = g.choice(keys.KEY_NAMES)
        with pytest.raises(SignatureError):
            mandates.verify(token, signer)
            raise AssertionError((g.seed_str, token))
        with pytest.raises(SignatureError):
            mandates.verify_checkout(token)
            raise AssertionError((g.seed_str, token))


def test_padding_bits_of_every_segment_are_not_malleable():
    """Exhaustive: every other base64url char in the last position of each segment (where unused bits live)."""
    for signer in keys.KEY_NAMES:
        token = mandates.sign(signer, {"type": "checkout", "a": 1})
        parts = token.split(".")
        for seg in range(3):
            for c in B64URL:
                if c == parts[seg][-1]:
                    continue
                bad = parts[:]
                bad[seg] = bad[seg][:-1] + c
                with pytest.raises(SignatureError):
                    mandates.verify(".".join(bad), signer)
                    raise AssertionError((signer, seg, c))
