"""TBC Checkout-ის ადაპტერი: token, create (preAuth), status, completion, cancel.

ერთი კოდი ორ backend-ზე: TBC_BASE_URL მიუთითებს sandbox-ს ან ლოკალურ ემულატორს.
ამ მოდულს მხოლოდ policy/gateway.py იძახებს.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

FINAL_STATUSES = {"Succeeded", "Failed", "Expired", "WaitingConfirm"}


class TbcError(Exception):
    """problem+json: type, title, status, detail, systemCode."""

    def __init__(self, http_status: int, problem: dict[str, Any] | str):
        self.http_status = http_status
        self.problem = problem if isinstance(problem, dict) else {"detail": problem}
        super().__init__(f"TBC {http_status}: {self.problem.get('title') or ''} {self.problem.get('detail') or ''}".strip())


@dataclass
class Payment:
    pay_id: str
    status: str
    amount: Optional[float] = None
    confirmed_amount: Optional[float] = None
    returned_amount: Optional[float] = None
    result_code: Optional[str] = None
    approval_url: Optional[str] = None
    raw: dict = field(default_factory=dict)

    @classmethod
    def from_json(cls, data: dict) -> "Payment":
        approval = next((l.get("uri") or l.get("href") for l in data.get("links") or []
                         if l.get("rel") == "approval_url"), None)
        return cls(pay_id=data.get("payId") or data.get("PaymentId"), status=data.get("status"),
                   amount=data.get("amount"), confirmed_amount=data.get("confirmedAmount"),
                   returned_amount=data.get("returnedAmount"), result_code=data.get("resultCode"),
                   approval_url=approval, raw=data)


class TbcClient:
    def __init__(self, base_url: str, api_key: str, client_id: str, client_secret: str,
                 transport: httpx.AsyncBaseTransport | None = None, timeout: float = 20.0):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.client_id = client_id
        self.client_secret = client_secret
        self._http = httpx.AsyncClient(base_url=self.base_url, transport=transport, timeout=timeout)
        self._token: Optional[str] = None
        self._token_exp = 0.0
        self._token_lock = asyncio.Lock()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _access_token(self) -> str:
        async with self._token_lock:
            if self._token and time.time() < self._token_exp - 300:
                return self._token
            # დოკუმენტაციის ცხრილში client_id-ია, curl-ის მაგალითში client_Id; ჯერ პირველი.
            r = await self._http.post("/v1/tpay/access-token", headers={"apikey": self.api_key},
                                      data={"client_id": self.client_id, "client_secret": self.client_secret})
            if r.status_code == 400:
                r = await self._http.post("/v1/tpay/access-token", headers={"apikey": self.api_key},
                                          data={"client_Id": self.client_id, "client_secret": self.client_secret})
            body = self._json_or_raise(r)
            self._token = body["access_token"]
            self._token_exp = time.time() + float(body.get("expires_in", 86400))
            return self._token

    async def _request(self, method: str, path: str, json: Any = None) -> dict:
        token = await self._access_token()
        headers = {"apikey": self.api_key, "Authorization": f"Bearer {token}"}
        r = await self._http.request(method, path, headers=headers, json=json)
        if r.status_code == 401:            # token-ის ვადა: ერთხელ განვაახლოთ
            self._token = None
            headers["Authorization"] = f"Bearer {await self._access_token()}"
            r = await self._http.request(method, path, headers=headers, json=json)
        return self._json_or_raise(r)

    @staticmethod
    def _json_or_raise(r: httpx.Response) -> dict:
        if r.status_code >= 400:
            try:
                problem = r.json()
            except ValueError:
                problem = r.text
            raise TbcError(r.status_code, problem)
        if not r.content:
            return {}
        try:
            return r.json()
        except ValueError:
            return {}

    async def create_payment(self, *, order_id: str, amount: float, currency: str, extra: str,
                             return_url: str, callback_url: str, pre_auth: bool = True,
                             expiration_minutes: int = 12) -> Payment:
        body = {
            "amount": {"currency": currency, "total": round(amount, 2)},
            "returnurl": return_url,
            "callbackUrl": callback_url,
            "preAuth": pre_auth,
            "language": "KA",
            "merchantPaymentId": order_id,
            "description": f"Order {order_id}"[:30],
            "extra": extra[:25],
            "expirationMinutes": min(expiration_minutes, 12),
        }
        return Payment.from_json(await self._request("POST", "/v1/tpay/payments", body))

    async def get_payment(self, pay_id: str) -> Payment:
        return Payment.from_json(await self._request("GET", f"/v1/tpay/payments/{pay_id}"))

    async def complete(self, pay_id: str, amount: float) -> Payment:
        data = await self._request("POST", f"/v1/tpay/payments/{pay_id}/completion",
                                   {"amount": round(amount, 2)})
        return Payment.from_json({"payId": pay_id, **data})

    async def cancel(self, pay_id: str, amount: Optional[float] = None) -> None:
        """სრული cancel სხეულის გარეშე. preAuth-ზე ნაწილობრივი cancel ჩამოჭრამდე არ მუშაობს."""
        await self._request("POST", f"/v1/tpay/payments/{pay_id}/cancel",
                            None if amount is None else {"amount": round(amount, 2)})
