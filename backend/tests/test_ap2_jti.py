from __future__ import annotations

import jwt
import pytest

from daraji_backend.ap2 import mandates
from daraji_backend.ap2.bundle import verify_bundle

CO = "checkout.jwt.value"


def _claims(token: str) -> dict:
    return jwt.decode(token, options={"verify_signature": False})


def test_mode_follows_parameter():
    default = mandates.sign_payment_mandate(CO, 10, "GEL", "merchant_a")
    human = mandates.sign_payment_mandate(CO, 10, "GEL", "merchant_a", human_present=True)
    assert _claims(default)["mode"] == "human_not_present"
    assert _claims(human)["mode"] == "human_present"


def test_every_token_has_unique_jti():
    open_m = mandates.sign_open_mandate("M-1", {"max_amount": 100}, 600)
    tokens = [
        open_m,
        mandates.sign_checkout_mandate(CO, open_m),
        mandates.sign_payment_mandate(CO, 10, "GEL", "merchant_a"),
        mandates.sign_payment_mandate(CO, 10, "GEL", "merchant_a"),
        mandates.sign_receipt("ref", "pay-1", "Succeeded", 10.0, "hold"),
        mandates.sign("merchant_a", {"type": "checkout"}, ttl_seconds=60),
    ]
    jtis = [_claims(t).get("jti") for t in tokens]
    assert all(jtis)
    assert len(set(jtis)) == len(jtis)


def test_consume_payment_mandate_rejects_replay():
    pm = mandates.sign_payment_mandate(CO, 10, "GEL", "merchant_a")
    assert mandates.consume_payment_mandate(pm)["type"] == "payment_mandate"
    with pytest.raises(mandates.ReplayError):
        mandates.consume_payment_mandate(pm)
    # read-only verification stays repeatable
    assert mandates.verify(pm, "agent", verify_exp=False)["jti"]


def test_consume_rejects_legacy_token_without_jti():
    legacy = jwt.encode(
        {"iss": "agent", "iat": 1, "type": "payment_mandate"},
        mandates.keys.private_key("agent"),
        algorithm=mandates.ALG,
        headers={"kid": "agent"},
    )
    assert mandates.verify(legacy, "agent", verify_exp=False)  # still verifies
    assert verify_bundle({"state": "NEW", "payment_mandate": legacy})["warnings"]
    with pytest.raises(mandates.ReplayError):
        mandates.consume_payment_mandate(legacy)


def test_verify_bundle_on_fresh_bundle_and_repeatable():
    om = mandates.sign_open_mandate("M-1", {"max_amount": 100}, 600)
    co = mandates.sign("merchant_a", {"type": "checkout", "merchant_id": "merchant_a", "total": 10.0}, ttl_seconds=60)
    cm = mandates.sign_checkout_mandate(co, om)
    pm = mandates.sign_payment_mandate(co, 10.0, "GEL", "merchant_a", human_present=True)
    receipt = mandates.sign_receipt(mandates.sha256_hex(pm), "pay-1", "WaitingConfirm", 10.0, "hold")
    bundle = {
        "state": "HELD",
        "pay_id": "pay-1",
        "open_mandate": om,
        "checkout_jwt": co,
        "checkout_mandate": cm,
        "payment_mandate": pm,
        "receipts": [receipt],
        "audit": [],
    }
    for _ in range(2):
        res = verify_bundle(bundle)
        assert res["ok"], res["problems"]
        assert "warnings" not in res
    assert mandates.consume_payment_mandate(pm)
    assert verify_bundle(bundle)["ok"]
