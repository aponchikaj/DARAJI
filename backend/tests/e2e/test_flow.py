"""The whole demo path on real processes, twice back to back with a demo reset in between (state isolation)."""

from __future__ import annotations

from tests.e2e.harness import Stack

QUERY = "ყურსასმენი"


def run_flow(st: Stack) -> dict:
    """Every scenario the demo shows; returns what must be identical on a second run."""
    out: dict = {}
    c = st.api.get("/api/products/compare", params={"query": QUERY}).json()
    b104 = next(i for i in c["items"] if i["product_id"] == "B-104")
    out["compare"] = (b104["claimed_discount_pct"], b104["real_discount_pct"], c["blocked_merchants"])
    out["merchants"] = sorted({i["merchant_id"] for i in c["items"]})

    r = st.buy("merchant_b", "B-104")  # fake stock
    out["fake_stock"] = (r.status_code, r.json().get("error"), r.json().get("step"))
    r = st.buy("merchant_b", "B-105")  # fake discount
    out["fake_discount"] = r.json()["decision"]["outcome"], "P6" in r.json()["decision"]["failed_rules"]
    r = st.buy("merchant_b", "B-106")  # injection
    out["injection"] = r.json()["decision"]["outcome"], "P8" in r.json()["decision"]["failed_rules"]
    out["blocked_after_p8"] = st.api.get("/api/products/compare", params={"query": QUERY}).json()["blocked_merchants"]

    # honest purchase -> hold -> broken item -> release
    o = st.buy("merchant_a", "A-101").json()
    st.pay(o["pay_id"], order_id=o["order_id"], want="HELD")
    held = st.api.get(f"/api/orders/{o['order_id']}").json()
    st.api.post(f"/api/demo/orders/{o['order_id']}/deliver", json={"damaged": True}).raise_for_status()
    p = st.photo(o["order_id"], "mock_broken.jpg").json()
    insp = st.api.get(f"/api/orders/{o['order_id']}/inspection").json()
    out["release"] = (o["order_id"], o["state"], held["state"], p["order"]["state"], insp["verdict"]["damage"])

    # above auto-approve -> human approval -> minor defect -> 15% off
    o = st.buy("merchant_a", "A-102").json()
    pay_id = st.api.post(f"/api/orders/{o['order_id']}/approve").json()["pay_id"]
    st.pay(pay_id, order_id=o["order_id"], want="HELD")
    st.api.post(f"/api/demo/orders/{o['order_id']}/deliver", json={})
    st.photo(o["order_id"], "mock_minor.jpg")
    partial = st.api.post(f"/api/orders/{o['order_id']}/offer", json={"accept": True}).json()
    out["partial"] = (o["state"], partial["state"])

    # declined card
    o = st.buy("merchant_a", "A-103").json()
    st.pay(o["pay_id"], "decline", order_id=o["order_id"], want="PAYMENT_FAILED")
    out["declined"] = st.api.get(f"/api/orders/{o['order_id']}").json()["state"]

    # 24 h timer -> automatic capture, then the AP2 evidence verifies link by link
    o = st.buy("merchant_a", "A-201").json()
    st.pay(o["pay_id"], order_id=o["order_id"], want="HELD")
    st.api.post(f"/api/demo/orders/{o['order_id']}/deliver", json={})
    cap = st.api.post(f"/api/demo/orders/{o['order_id']}/fast-forward", json={"timer": "auto_capture"}).json()
    v = st.api.get(f"/api/orders/{o['order_id']}/verify").json()
    out["captured"] = (cap["state"], v["ok"], len(v["checks"]), [x["id"] for x in v["checks"] if not x["ok"]])

    out["orders"] = [(x["order_id"], x["state"]) for x in st.api.get("/api/orders").json()]
    out["chain_ok"] = st.audit()["chain_ok"]
    return out


EXPECTED = {
    "compare": (43, 5, []),
    "merchants": ["merchant_a", "merchant_b", "merchant_c"],
    "fake_stock": (409, "OUT_OF_STOCK", "reserve"),
    "fake_discount": ("NEEDS_APPROVAL", True),
    "injection": ("DENY", True),
    "blocked_after_p8": ["merchant_b"],
    "partial": ("APPROVAL_PENDING", "PARTIAL_CAPTURED"),
    "declined": "PAYMENT_FAILED",
    "captured": ("CAPTURED", True, 13, []),
    "chain_ok": True,
}


def test_full_flow_twice_back_to_back(stack: Stack):
    first = run_flow(stack)
    for k, v in EXPECTED.items():
        assert first[k] == v, k
    assert first["release"][1:] == ("PAYMENT_CREATED", "HELD", "RELEASED", "major")

    reset = stack.api.post("/api/demo/reset").json()
    assert reset["ok"] and reset["released_holds"] == []
    assert stack.api.get("/api/orders").json() == []
    first_entry = stack.audit()["entries"][0]
    assert first_entry["action"] == "demo_reset"
    assert first_entry["detail"]["previous_last_hash"] == reset["previous_last_hash"]

    second = run_flow(stack)
    # same ids, same states, same decisions: nothing leaked from run 1 (blocks, stock, V1 spend, numbering)
    assert second == first
