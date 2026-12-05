"""Evidence bundle for a dispute: one JSON plus verify_bundle(bundle)."""

from __future__ import annotations

import json
import re
from datetime import date

from daraji_backend.ap2 import mandates
from daraji_backend.audit.log import _entry_hash
from daraji_backend.contracts import OpenMandate, Order


def build_bundle(
    order: Order,
    mandate: OpenMandate | None,
    photos: list[dict],
    audit: list[dict],
    audit_head: dict | None = None,
) -> dict:
    """audit_head (AI-48, optional): audit.log.head_snapshot() at build time; the key is present only when given."""
    bundle = {
        "order_id": order.order_id,
        "state": order.state.value,
        "pay_id": order.pay_id,
        "open_mandate": mandate.jwt if mandate else None,
        "checkout_jwt": order.checkout_jwt,
        "checkout_mandate": order.checkout_mandate_jwt,
        "payment_mandate": order.payment_mandate_jwt,
        "receipts": order.receipts,
        "photos_sha256": [p["sha256"] for p in photos],
        "inspector_verdict": order.verdict.model_dump() if order.verdict else None,
        "fraud_signals": order.fraud_signals,
        "audit": audit,
        "amounts": {
            "authorized": order.total,
            "pending_offer": order.pending_offer,
            "confirmed": order.confirmed_amount,
            "returned": None if order.confirmed_amount is None else round(order.total - order.confirmed_amount, 2),
        },
    }
    if audit_head is not None:
        bundle["audit_head"] = {k: audit_head.get(k) for k in ("seq", "hash", "checkpoint")}
    return bundle


MONEY_STATES = {"PAYMENT_CREATED", "HELD", "INSPECTING", "HUMAN_REVIEW", "CAPTURED", "PARTIAL_CAPTURED", "RELEASED"}


def verify_bundle(bundle: dict) -> dict:
    """Re-verify every signature and check that the hashes link up."""
    problems: list[str] = []
    warnings: list[str] = []

    def check(token: str | None, signer: str, label: str) -> dict | None:
        if not token:
            problems.append(f"{label}: missing")
            return None
        try:
            claims = mandates.verify(token, signer, verify_exp=False)
            if not claims.get("jti"):
                warnings.append(f"{label}: no jti (legacy token, replay protection not applicable)")
            return claims
        except mandates.SignatureError as exc:
            problems.append(f"{label}: {exc}")
            return None

    def typed(claims: dict | None, want: str, label: str) -> dict | None:
        # a validly signed token of another type (e.g. a checkout mandate offered as the payment mandate)
        if claims is not None and claims.get("type") != want:
            problems.append(f"{label}: token type is not {want}")
            return None
        return claims

    om = typed(check(bundle.get("open_mandate"), "user", "open_mandate"), "open_mandate", "open_mandate")
    co_jwt = bundle.get("checkout_jwt")
    co = None
    if not co_jwt:
        problems.append("checkout_jwt: missing")
    else:
        try:  # only a merchant key may sign a checkout (never user, agent or payments); garbage is a problem
            signer = mandates.checkout_signer(mandates.jwt.decode(co_jwt, options={"verify_signature": False}))
            co = typed(check(co_jwt, signer, "checkout_jwt"), "checkout", "checkout_jwt")
        except (mandates.jwt.PyJWTError, mandates.SignatureError) as exc:
            problems.append(f"checkout_jwt: {exc}")
    chash = mandates.checkout_hash(co_jwt) if co_jwt else None

    # once money moved (or receipts exist), both closed mandates are mandatory
    money_moved = bool(bundle.get("receipts")) or bundle.get("state") in MONEY_STATES
    if money_moved:
        for key in ("checkout_mandate", "payment_mandate"):
            if not bundle.get(key):
                problems.append(f"{key}: missing although a payment exists")

    if bundle.get("checkout_mandate"):
        cm = typed(
            check(bundle["checkout_mandate"], "agent", "checkout_mandate"), "checkout_mandate", "checkout_mandate"
        )
        if cm and cm.get("checkout_hash") != chash:
            problems.append("checkout_mandate: checkout_hash mismatch")
        if cm and om and cm.get("open_mandate_hash") != mandates.sha256_hex(bundle["open_mandate"]):
            problems.append("checkout_mandate: open_mandate_hash mismatch")
    pm = None
    if bundle.get("payment_mandate"):
        pm = typed(check(bundle["payment_mandate"], "agent", "payment_mandate"), "payment_mandate", "payment_mandate")
        if pm and pm.get("checkout_hash") != chash:
            problems.append("payment_mandate: checkout_hash mismatch")
        if pm and co and not _same_amount(pm.get("amount"), co.get("total")):
            problems.append("payment_mandate: amount differs from signed checkout")
        if pm and co and pm.get("currency") != co.get("currency", "GEL"):
            problems.append("payment_mandate: currency differs from signed checkout")
        if pm and co and pm.get("payee") != co.get("merchant_id"):
            problems.append("payment_mandate: payee differs from checkout merchant")
    if om and co and not _within(co.get("total"), om.get("max_amount")):
        problems.append("checkout total exceeds open mandate max_amount")
    if om and co and co.get("currency", "GEL") != om.get("currency", "GEL"):
        problems.append("checkout currency differs from open mandate currency")

    ref = mandates.sha256_hex(bundle["payment_mandate"]) if bundle.get("payment_mandate") else None
    for i, r in enumerate(bundle.get("receipts") or []):
        claims = check(r, "payments", f"receipt[{i}]")
        if not claims:
            continue
        if ref is None or claims.get("reference") != ref:
            problems.append(f"receipt[{i}]: not tied to this order's payment mandate")
        if bundle.get("pay_id") and claims.get("tbc_pay_id") != bundle["pay_id"]:
            problems.append(f"receipt[{i}]: TBC payId differs from this order's payment")

    prev = None
    for e in bundle.get("audit") or []:
        # the bundle holds only this order's entries, so only their order is checked
        if prev and e["seq"] <= prev:
            problems.append("audit: entries out of order")
        prev = e["seq"]
    if bundle.get("audit_head") is not None:
        problems.extend(_audit_head_problems(bundle["audit_head"], bundle.get("audit") or []))
    result: dict = {"ok": not problems, "problems": problems}
    if warnings:  # key only present when something is flagged, keeps the existing response shape
        result["warnings"] = warnings
    return result


def _num(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _same_amount(a: object, b: object) -> bool:
    x, y = _num(a), _num(b)
    return x is not None and y is not None and abs(x - y) <= 0.001


def _within(total: object, limit: object) -> bool:
    x, y = _num(total), _num(limit)
    return x is not None and y is not None and 0 < x <= y + 0.001


def _audit_head_problems(head: dict, entries: list[dict]) -> list[str]:
    """AI-48: the head is not behind any bundled entry; its checkpoint is signed by the payments key and not ahead."""
    from daraji_backend.audit.log import check_checkpoint_signature

    out: list[str] = []
    seq = head.get("seq")
    if not isinstance(seq, int) or not re.fullmatch(r"[0-9a-f]{64}", str(head.get("hash") or "")):
        return ["audit_head: malformed"]
    if any(e.get("seq", 0) > seq for e in entries):
        out.append("audit_head: an audit entry is newer than the recorded head")
    cp = head.get("checkpoint")
    if cp:
        if reason := check_checkpoint_signature(cp):
            out.append(f"audit_head: checkpoint signature: {reason}")
        elif cp.get("seq", 0) > seq:
            out.append("audit_head: checkpoint is ahead of the head (chain truncated)")
        elif cp.get("seq") == seq and cp.get("head_hash") != head.get("hash"):
            out.append("audit_head: head hash differs from its checkpoint")
    return out


# --- AI-44: per-link verification for the "Verify evidence" button ------------------------------------------------

_SAFE_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
NA_KA = "არ ეხება: გადახდა ჯერ არ შექმნილა"

LABELS_KA = {
    "open_mandate": "ღია მანდატი ხელმოწერილია მომხმარებლის გასაღებით და აქტიურია",
    "checkout_sig": "კალათა (checkout JWT) ხელმოწერილია მაღაზიის გასაღებით",
    "checkout_hash": "დახურულ მანდატში checkout_hash = sha256(checkout JWT)",
    "payment_mandate_sig": "გადახდის მანდატი ხელმოწერილია აგენტის გასაღებით",
    "payment_amount": "გადახდის მანდატის თანხა = შეკვეთის ჯამი",
    "payment_payee": "გადახდის მანდატის მიმღები = კალათის მაღაზია",
    "payment_mode": "რეჟიმი human_present მხოლოდ მაშინ, როცა შეკვეთას დასტური სჭირდებოდა",
    "within_max_amount": "თანხა მანდატის ლიმიტის ფარგლებშია",
    "within_categories": "კატეგორია მანდატის სიაშია",
    "within_deadline": "მიწოდების თარიღი მანდატის ვადამდეა",
    "receipts": "ქვითრები ხელმოწერილია გადახდების გასაღებით და თანხები თანმიმდევრულია",
    "tbc_extra": "TBC extra შეიცავს checkout_hash-ის პირველ 12 სიმბოლოს",
    "audit_chain": "ამ შეკვეთის აუდიტის ჯაჭვი მთლიანია",
}
CHECK_IDS = tuple(LABELS_KA)


def _id(value: object) -> str:
    """Echo ids only when they look like ids; anything else (merchant free text) is never shown."""
    text = str(value) if value is not None else ""
    return text if _SAFE_ID.match(text) else "(არავალიდური id)"


def _money(value: object) -> str:
    try:
        return f"{float(value):.2f}"  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "(არ არის)"


def _claims(token: str | None, signer: str) -> tuple[dict | None, str]:
    """(claims, "") when the signature holds, else (None, Georgian reason). Read-only: never consumes a jti."""
    if not token:
        return None, "ტოკენი აკლია"
    if signer not in mandates.keys.KEY_NAMES:
        return None, f"უცნობი ხელმომწერი: {_id(signer)}"
    try:
        return mandates.verify(token, signer, verify_exp=False), ""
    except mandates.SignatureError:
        return None, f"ხელმოწერა არ ემთხვევა გასაღებს „{signer}“"


def _date(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def verify_chain(bundle: dict, context: dict | None = None) -> dict:
    """Independent per-link checks of one order's evidence: {"ok", "checks": [{id, label_ka, ok, detail_ka}]}.

    `context` carries facts that are not in the bundle itself (the route fills it, tests may tamper with it):
    mandate_status, needed_approval (bool | None), tbc_extra (str | None, None = TBC not asked),
    tbc_error (bool), chain_ok (bool | None), chain_broken_at (int | None).
    Details hold ids, numbers and fixed text only, never merchant strings.
    """
    ctx = context or {}
    checks: list[dict] = []

    def rec(cid: str, ok: bool, detail_ka: str = "") -> None:
        checks.append(
            {"id": cid, "label_ka": LABELS_KA[cid], "ok": ok, "detail_ka": detail_ka or ("სწორია" if ok else "")}
        )

    authorized = (bundle.get("amounts") or {}).get("authorized")
    money_moved = bool(bundle.get("receipts")) or bundle.get("state") in MONEY_STATES or bool(bundle.get("pay_id"))

    # 1. open mandate: user key, active, still valid when the checkout was used
    om_jwt = bundle.get("open_mandate")
    om, why = _claims(om_jwt, "user")
    co_jwt = bundle.get("checkout_jwt")
    try:
        unverified = mandates.jwt.decode(co_jwt, options={"verify_signature": False}) if co_jwt else {}
    except mandates.jwt.PyJWTError:
        unverified = {}
    if not om:
        rec("open_mandate", False, why)
    elif om.get("type") != "open_mandate":
        rec("open_mandate", False, "ტოკენის ტიპი არ არის open_mandate")
    elif ctx.get("mandate_status") not in (None, "active"):
        rec("open_mandate", False, f"მოსალოდნელი სტატუსი active, ნაპოვნი {_id(ctx.get('mandate_status'))}")
    elif om.get("exp") and unverified.get("iat") and unverified["iat"] > om["exp"]:
        rec("open_mandate", False, f"კალათა შეიქმნა {unverified['iat']}-ზე, მანდატი ვადაგასულია {om['exp']}-დან")
    else:
        rec("open_mandate", True, f"მანდატი {_id(om.get('mandate_id'))}, სტატუსი active")

    # 2. checkout JWT: the merchant key named in it
    signer = str(unverified.get("merchant_id") or "")
    co, why = (None, "კალათის ტოკენი აკლია") if not co_jwt else (None, "")
    if co_jwt:
        if not signer.startswith("merchant_"):
            why = f"ხელმომწერი არ არის მაღაზია: {_id(signer)}"
        else:
            co, why = _claims(co_jwt, signer)
    rec("checkout_sig", bool(co), why or f"მაღაზია {_id(signer)}")
    chash = mandates.checkout_hash(co_jwt) if co_jwt else None

    # 3. closed checkout mandate: agent key, checkout_hash and open_mandate_hash link up
    cm_jwt = bundle.get("checkout_mandate")
    if not cm_jwt:
        rec(
            "checkout_hash", not money_moved, "დახურული მანდატი აკლია, თუმცა გადახდა არსებობს" if money_moved else NA_KA
        )
    else:
        cm, why = _claims(cm_jwt, "agent")
        if not cm:
            rec("checkout_hash", False, f"დახურული მანდატი: {why}")
        elif cm.get("checkout_hash") != chash:
            rec(
                "checkout_hash",
                False,
                f"მოსალოდნელი {str(chash)[:12]}…, ნაპოვნი {_id(str(cm.get('checkout_hash'))[:12])}…",
            )
        elif om_jwt and cm.get("open_mandate_hash") != mandates.sha256_hex(om_jwt):
            rec(
                "checkout_hash",
                False,
                f"open_mandate_hash: მოსალოდნელი {mandates.sha256_hex(om_jwt)[:12]}…, "
                f"ნაპოვნი {_id(str(cm.get('open_mandate_hash'))[:12])}…",
            )
        else:
            rec("checkout_hash", True, f"{str(chash)[:12]}…")

    # 4. payment mandate: agent key, amount, payee, mode
    pm_jwt = bundle.get("payment_mandate")
    pm = None
    if not pm_jwt:
        missing = "გადახდის მანდატი აკლია, თუმცა გადახდა არსებობს"
        for cid in ("payment_mandate_sig", "payment_amount", "payment_payee", "payment_mode"):
            rec(cid, not money_moved, missing if money_moved else NA_KA)
    else:
        pm, why = _claims(pm_jwt, "agent")
        if pm and pm.get("checkout_hash") != chash:
            pm, why = (
                None,
                f"checkout_hash: მოსალოდნელი {str(chash)[:12]}…, ნაპოვნი {_id(str(pm.get('checkout_hash'))[:12])}…",
            )
        rec("payment_mandate_sig", bool(pm), why or "ხელმოწერა და checkout_hash სწორია")
        if not pm:
            for cid in ("payment_amount", "payment_payee", "payment_mode"):
                rec(cid, False, "გადახდის მანდატი ვერ გადამოწმდა")
        else:
            amount = pm.get("amount")
            bad = []
            if authorized is not None and abs(float(amount or 0) - float(authorized)) > 0.001:
                bad.append(f"შეკვეთის ჯამი {_money(authorized)}")
            if co and abs(float(amount or 0) - float(co.get("total", -1))) > 0.001:
                bad.append(f"კალათის ჯამი {_money(co.get('total'))}")
            rec(
                "payment_amount",
                not bad,
                f"მოსალოდნელი {', '.join(bad)}, ნაპოვნი მანდატში {_money(amount)}" if bad else f"{_money(amount)} GEL",
            )
            expected_payee = co.get("merchant_id") if co else signer
            ok = pm.get("payee") == expected_payee
            rec(
                "payment_payee",
                ok,
                f"{_id(expected_payee)}"
                if ok
                else f"მოსალოდნელი {_id(expected_payee)}, ნაპოვნი {_id(pm.get('payee'))}",
            )
            needed = ctx.get("needed_approval")
            mode = pm.get("mode")
            if needed is None:
                rec("payment_mode", mode in ("human_present", "human_not_present"), f"რეჟიმი {_id(mode)}")
            else:
                want = "human_present" if needed else "human_not_present"
                ok = mode == want
                rec("payment_mode", ok, want if ok else f"მოსალოდნელი {want}, ნაპოვნი {_id(mode)}")

    # 5. inside the open mandate: amount, category, delivery date
    if not (om and co):
        for cid in ("within_max_amount", "within_categories", "within_deadline"):
            rec(cid, False, "ღია მანდატი ან კალათა ვერ გადამოწმდა")
    else:
        limit = om.get("max_amount")
        amounts = {"კალათის ჯამი": co.get("total"), "შეკვეთის ჯამი": authorized}
        if pm:
            amounts["მანდატის თანხა"] = pm.get("amount")
        over = [
            f"{name} {_money(v)}"
            for name, v in amounts.items()
            if v is not None and (limit is None or float(v) > float(limit) + 0.001)
        ]
        rec(
            "within_max_amount",
            not over,
            f"ლიმიტი {_money(limit)}, ნაპოვნი {', '.join(over)}"
            if over
            else f"{_money(co.get('total'))} ≤ {_money(limit)}",
        )
        allowed = om.get("categories")
        if not isinstance(allowed, list):
            rec("within_categories", False, "მანდატში კატეგორიები არ არის")
        else:
            outside = [
                str(i + 1) for i, item in enumerate(co.get("items") or []) if item.get("category") not in allowed
            ]
            rec(
                "within_categories",
                not outside,
                f"პოზიცია #{', #'.join(outside)} მანდატის {len(allowed)} კატეგორიაში არ შედის"
                if outside
                else f"{len(co.get('items') or [])} პოზიცია, {len(allowed)} დაშვებული კატეგორია",
            )
        deadline, delivery = _date(om.get("deadline")), _date(co.get("delivery_by"))
        if not deadline or not delivery:
            rec("within_deadline", False, "თარიღი აკლია ან არასწორია")
        else:
            ok = delivery <= deadline
            rec(
                "within_deadline",
                ok,
                f"{delivery.isoformat()} ≤ {deadline.isoformat()}"
                if ok
                else f"ვადა {deadline.isoformat()}, მიწოდება {delivery.isoformat()}",
            )

    # 6. receipts: payments key, tied to this payment, amounts consistent
    receipts = bundle.get("receipts") or []
    if not receipts:
        rec(
            "receipts",
            not bundle.get("pay_id"),
            "ქვითრები აკლია, თუმცა TBC გადახდა არსებობს" if bundle.get("pay_id") else NA_KA,
        )
    else:
        ref = mandates.sha256_hex(pm_jwt) if pm_jwt else None
        bad = []
        completed = 0.0
        for i, r in enumerate(receipts):
            claims, why = _claims(r, "payments")
            if not claims:
                bad.append(f"#{i + 1}: {why}")
                continue
            if claims.get("reference") != ref:
                bad.append(f"#{i + 1}: გადახდის მანდატს არ ებმის")
            if bundle.get("pay_id") and claims.get("tbc_pay_id") != bundle["pay_id"]:
                bad.append(
                    f"#{i + 1}: payId მოსალოდნელი {_id(bundle['pay_id'])}, ნაპოვნი {_id(claims.get('tbc_pay_id'))}"
                )
            amount = claims.get("amount")
            if amount is not None and authorized is not None and float(amount) > float(authorized) + 0.001:
                bad.append(f"#{i + 1}: თანხა {_money(amount)} > ავტორიზებული {_money(authorized)}")
            if claims.get("action") == "completion" and amount is not None:
                completed += float(amount)
        if authorized is not None and completed > float(authorized) + 0.001:
            bad.append(f"ჩამოჭრილი ჯამი {_money(completed)} > ავტორიზებული {_money(authorized)}")
        confirmed = (bundle.get("amounts") or {}).get("confirmed")
        if confirmed is not None and authorized is not None and float(confirmed) > float(authorized) + 0.001:
            bad.append(f"დადასტურებული {_money(confirmed)} > ავტორიზებული {_money(authorized)}")
        rec("receipts", not bad, "; ".join(bad) if bad else f"{len(receipts)} ქვითარი, ჩამოჭრილი {_money(completed)}")

    # 7. TBC extra carries the first 12 chars of checkout_hash
    want = str(chash)[:12] if chash else None
    if not bundle.get("pay_id"):
        rec("tbc_extra", True, NA_KA)
    elif ctx.get("tbc_error"):
        rec("tbc_extra", False, "TBC-დან გადახდის სტატუსი ვერ წავიკითხე")
    elif ctx.get("tbc_extra") is None:
        rec("tbc_extra", False, "TBC-მ extra ველი არ დააბრუნა")
    else:
        extra = str(ctx["tbc_extra"])
        ok = bool(want) and want in extra
        shown = extra if extra.isascii() and len(extra) <= 25 else "(არავალიდური)"
        rec("tbc_extra", ok, f"„{shown}“" if ok else f"მოსალოდნელი {want}, ნაპოვნი „{shown}“")

    # 8. audit: every entry of this order re-hashes to its stored hash, in order; whole chain intact
    bad = []
    prev = None
    for e in bundle.get("audit") or []:
        if prev is not None and e["seq"] <= prev:
            bad.append(f"ჩანაწერი #{e['seq']} რიგს არღვევს")
        prev = e["seq"]
        detail = json.dumps(e.get("detail") or {}, ensure_ascii=False, sort_keys=True, default=str)
        if _entry_hash(e["prev_hash"], e["ts"], e["order_id"], e["actor"], e["action"], detail) != e["hash"]:
            bad.append(f"ჩანაწერი #{e['seq']}: ჰეში არ ემთხვევა")
    if ctx.get("chain_ok") is False:
        bad.append(f"საერთო ჯაჭვი გაწყვეტილია ჩანაწერზე #{ctx.get('chain_broken_at')}")
    n = len(bundle.get("audit") or [])
    rec("audit_chain", not bad, "; ".join(bad[:3]) if bad else f"{n} ჩანაწერი, ჰეშები სწორია")

    return {"ok": all(c["ok"] for c in checks), "checks": checks}
