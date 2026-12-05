"""Local TBC Checkout emulator (port 8200).

Same five endpoints, fields and statuses. approval_url opens a page with two buttons:
"pay" and "card declined". Both send the callback with PaymentId.

Run: uv run uvicorn daraji_backend.emulator.app:app --port 8200
"""

from __future__ import annotations

import os
import secrets
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

PUBLIC_URL = os.environ.get("EMULATOR_PUBLIC_URL", "http://localhost:8200").rstrip("/")
DECLINE_CODES = [
    "decline_not_sufficient_funds",
    "decline_expired_card",
    "decline_suspected_fraud",
    "decline_restricted_card",
    "decline_invalid_card_number",
    "decline_card_not_effective",
    "decline_general",
    "check_with_acquirer",
]

CallbackSender = Callable[[str, dict], Awaitable[None]]


async def _http_callback(url: str, body: dict) -> None:
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(url, json=body)
    except httpx.HTTPError:
        pass  # TBC behaves the same: if the callback fails, polling covers it


def problem(status: int, title: str, detail: str, code: str = "EMU") -> JSONResponse:
    return JSONResponse(
        {"type": "about:blank", "title": title, "status": status, "detail": detail, "systemCode": code},
        status_code=status,
        media_type="application/problem+json",
    )


def create_app(callback_sender: CallbackSender = _http_callback) -> FastAPI:
    app = FastAPI(title="TBC Checkout emulator")
    app.state.payments: dict[str, dict[str, Any]] = {}
    app.state.tokens: set[str] = set()
    app.state.callback_sender = callback_sender

    def auth(request: Request) -> JSONResponse | None:
        if not request.headers.get("apikey"):
            return problem(401, "Unauthorized", "apikey header missing")
        token = (request.headers.get("authorization") or "").removeprefix("Bearer ").strip()
        if token not in app.state.tokens:
            return problem(401, "Unauthorized", "invalid or expired access token")
        return None

    def refresh_expiry(p: dict) -> None:
        if p["status"] in ("Created", "Processing") and time.time() > p["_expires_at"]:
            p["status"] = "Expired"
            p["resultCode"] = None

    def public(p: dict) -> dict:
        return {k: v for k, v in p.items() if not k.startswith("_")}

    async def fire_callback(p: dict, times: int = 1) -> None:
        for _ in range(times):
            await app.state.callback_sender(p["_callback_url"], {"PaymentId": p["payId"]})

    @app.post("/v1/tpay/access-token")
    async def access_token(request: Request):
        form = await request.form()
        if not request.headers.get("apikey"):
            return problem(401, "Unauthorized", "apikey header missing")
        if not (form.get("client_id") or form.get("client_Id")) or not form.get("client_secret"):
            return problem(400, "Bad Request", "client_id and client_secret are required")
        token = secrets.token_urlsafe(24)
        app.state.tokens.add(token)
        return {"access_token": token, "token_type": "Bearer", "expires_in": 86400}

    @app.post("/v1/tpay/payments")
    async def create_payment(request: Request):
        if err := auth(request):
            return err
        body = await request.json()
        amount = body.get("amount") or {}
        total = amount.get("total")
        if not isinstance(total, (int, float)) or total <= 0:
            return problem(400, "Bad Request", "amount.total must be positive")
        if amount.get("currency") != "GEL":
            return problem(400, "Bad Request", "only GEL is supported")
        if len(body.get("description") or "") > 30:
            return problem(400, "Bad Request", "description max 30 chars")
        extra = body.get("extra") or ""
        if len(extra) > 25 or not extra.isascii():
            return problem(400, "Bad Request", "extra max 25 ANSI chars")
        minutes = int(body.get("expirationMinutes") or 12)
        if not 1 <= minutes <= 12:
            return problem(400, "Bad Request", "expirationMinutes must be 1..12")
        if not body.get("callbackUrl"):
            return problem(400, "Bad Request", "callbackUrl is required")
        pay_id = "emu" + secrets.token_hex(8)
        p = {
            "payId": pay_id,
            "status": "Created",
            "currency": "GEL",
            "amount": round(float(total), 2),
            "confirmedAmount": 0.0,
            "returnedAmount": 0.0,
            "resultCode": None,
            "merchantPaymentId": body.get("merchantPaymentId"),
            "preAuth": bool(body.get("preAuth")),
            "extra": extra,
            "links": [{"uri": f"{PUBLIC_URL}/checkout/{pay_id}", "method": "REDIRECT", "rel": "approval_url"}],
            "_callback_url": body["callbackUrl"],
            "_return_url": body.get("returnurl"),
            "_expires_at": time.time() + minutes * 60,
        }
        app.state.payments[pay_id] = p
        return {
            "payId": pay_id,
            "status": "Created",
            "currency": "GEL",
            "amount": p["amount"],
            "links": p["links"],
            "transactionId": None,
            "preAuth": p["preAuth"],
        }

    @app.get("/v1/tpay/payments/{pay_id}")
    async def get_payment(pay_id: str, request: Request):
        if err := auth(request):
            return err
        p = app.state.payments.get(pay_id)
        if not p:
            return problem(404, "Not Found", f"payment {pay_id} not found")
        refresh_expiry(p)
        return public(p)

    @app.post("/v1/tpay/payments/{pay_id}/completion")
    async def completion(pay_id: str, request: Request):
        if err := auth(request):
            return err
        p = app.state.payments.get(pay_id)
        if not p:
            return problem(404, "Not Found", f"payment {pay_id} not found")
        if p["status"] != "WaitingConfirm":
            return problem(409, "Conflict", f"completion not allowed in status {p['status']}")
        amount = round(float((await request.json()).get("amount", 0)), 2)
        if amount <= 0 or amount > p["amount"]:
            return problem(400, "Bad Request", "completion amount must be >0 and <= authorized amount")
        p["status"] = "Succeeded"
        p["confirmedAmount"] = amount
        p["returnedAmount"] = round(p["amount"] - amount, 2)
        return {"status": "Succeeded", "confirmedAmount": amount, "payId": pay_id}

    @app.post("/v1/tpay/payments/{pay_id}/cancel")
    async def cancel(pay_id: str, request: Request):
        if err := auth(request):
            return err
        p = app.state.payments.get(pay_id)
        if not p:
            return problem(404, "Not Found", f"payment {pay_id} not found")
        raw = await request.body()
        amount = (await request.json()).get("amount") if raw else None
        if p["status"] == "WaitingConfirm":
            if amount is not None and round(float(amount), 2) != p["amount"]:
                return problem(400, "Bad Request", "partial cancel is not supported before completion")
            p["status"] = "Returned"
            p["returnedAmount"] = p["amount"]
        elif p["status"] == "Succeeded":
            refund = p["confirmedAmount"] if amount is None else round(float(amount), 2)
            if refund > p["confirmedAmount"] - p["returnedAmount"] + 1e-9:
                return problem(400, "Bad Request", "refund exceeds confirmed amount")
            p["returnedAmount"] = round(p["returnedAmount"] + refund, 2)
            p["status"] = "Returned" if p["returnedAmount"] >= p["confirmedAmount"] else "PartialReturned"
        else:
            return problem(409, "Conflict", f"cancel not allowed in status {p['status']}")
        return JSONResponse({}, status_code=200)

    # --- test payment page (approval_url) ---------------------------------------

    @app.get("/checkout/{pay_id}", response_class=HTMLResponse)
    async def checkout_page(pay_id: str):
        p = app.state.payments.get(pay_id)
        if not p:
            return HTMLResponse("<h1>გადახდა ვერ მოიძებნა</h1>", status_code=404)
        refresh_expiry(p)
        options = "".join(f"<option>{c}</option>" for c in DECLINE_CODES)
        return f"""<!doctype html><html lang="ka"><meta charset="utf-8">
<title>TBC ემულატორი</title>
<body style="font-family:system-ui;max-width:420px;margin:48px auto">
<h2>TBC Checkout · ემულატორი</h2>
<p>შეკვეთა <b>{p["merchantPaymentId"]}</b> · <b>{p["amount"]:.2f} ₾</b> · {"დაბლოკვა (preAuth)" if p["preAuth"] else "გადახდა"}</p>
<p>სტატუსი: <code>{p["status"]}</code></p>
<form method="post" action="/checkout/{pay_id}/pay"><button style="padding:10px 18px">გადახდა</button></form>
<form method="post" action="/checkout/{pay_id}/decline" style="margin-top:12px">
<select name="code">{options}</select> <button style="padding:10px 18px">ბარათი უარყოფილია</button></form>
</body></html>"""

    async def _finish(pay_id: str, approve: bool, code: str | None, double_callback: bool):
        p = app.state.payments.get(pay_id)
        if not p:
            return problem(404, "Not Found", f"payment {pay_id} not found")
        refresh_expiry(p)
        if p["status"] not in ("Created", "Processing"):
            return problem(409, "Conflict", f"payment already {p['status']}")
        if approve:
            p["status"] = "WaitingConfirm" if p["preAuth"] else "Succeeded"
            p["resultCode"] = "approved"
            if not p["preAuth"]:
                p["confirmedAmount"] = p["amount"]
        else:
            p["status"] = "Failed"
            p["resultCode"] = code if code in DECLINE_CODES else "decline_general"
        await fire_callback(p, times=2 if double_callback else 1)
        return p

    @app.post("/checkout/{pay_id}/pay")
    async def pay(pay_id: str, double_callback: bool = False):
        p = await _finish(pay_id, True, None, double_callback)
        if isinstance(p, JSONResponse):
            return p
        return RedirectResponse(p["_return_url"] or "/", status_code=303) if p["_return_url"] else public(p)

    @app.post("/checkout/{pay_id}/decline")
    async def decline(pay_id: str, code: str = Form("decline_not_sufficient_funds"), double_callback: bool = False):
        p = await _finish(pay_id, False, code, double_callback)
        if isinstance(p, JSONResponse):
            return p
        return RedirectResponse(p["_return_url"] or "/", status_code=303) if p["_return_url"] else public(p)

    # --- test hooks --------------------------------------------------------------

    @app.post("/_emulator/{pay_id}/expire")
    async def force_expire(pay_id: str):
        p = app.state.payments[pay_id]
        p["_expires_at"] = 0
        refresh_expiry(p)
        return public(p)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8200)
