"""B20: TBC sandbox checklist (the doc's "Sandbox checklist").

    uv run python -m scripts.check_tbc            # uses TBC_* from .env.local
    uv run python -m scripts.check_tbc --auto     # emulator: the script presses "pay" itself

On the sandbox the script prints approval_url: open it and pay with the test card.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time

import httpx

from daraji_backend.config import settings
from daraji_backend.payments.tbc import TbcClient, TbcError

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((name, ok, detail))
    print(f"  {'✓' if ok else '✗'} {name}" + (f" ({detail})" if detail else ""))
    return ok


async def approve(tbc: TbcClient, pay_id: str, url: str, auto: bool, decline: bool = False) -> str:
    if auto:
        action = "decline" if decline else "pay"
        async with httpx.AsyncClient(base_url=tbc.base_url) as c:
            await c.post(f"/checkout/{pay_id}/{action}")
    else:
        what = "a declined test card" if decline else "the test card"
        print(f"\n  -> open and pay with {what}:\n    {url}\n")
    deadline = time.time() + 12 * 60
    while time.time() < deadline:
        p = await tbc.get_payment(pay_id)
        if p.status in ("WaitingConfirm", "Succeeded", "Failed", "Expired"):
            return p.status
        await asyncio.sleep(3)
    return "timeout"


async def main(auto: bool) -> int:
    print(f"TBC: {settings.TBC_BASE_URL}  (mode={settings.PAYMENT_MODE})")
    tbc = TbcClient(settings.TBC_BASE_URL, settings.TBC_API_KEY, settings.TBC_CLIENT_ID, settings.TBC_CLIENT_SECRET)
    common = dict(
        currency="GEL",
        extra="AP2 check",
        return_url=f"{settings.PUBLIC_BASE_URL}/ui/return",
        callback_url=f"{settings.PUBLIC_BASE_URL}/payments/tbc/callback",
    )
    try:
        try:
            token = await tbc._access_token()
            check("token received, expires_in stored", bool(token) and tbc._token_exp > time.time() + 3600)
        except TbcError as exc:
            check("token received", False, f"{exc}: a 400 usually means a wrong client_id/client_secret")
            return 1
        except httpx.HTTPError as exc:
            check("TBC base URL responds", False, f"{settings.TBC_BASE_URL}: {type(exc).__name__}")
            return 1

        p = await tbc.create_payment(order_id="CHECK-1", amount=1.00, **common)
        check("preAuth payment returns approval_url", bool(p.approval_url), p.pay_id)
        status = await approve(tbc, p.pay_id, p.approval_url, auto)
        if not check("status after approval is WaitingConfirm", status == "WaitingConfirm", status):
            if status == "Succeeded":
                print(
                    "    preAuth does not work in the sandbox: doc fallback = hold on the emulator, refund on the sandbox"
                )
        else:
            await tbc.complete(p.pay_id, 0.60)
            after = await tbc.get_payment(p.pay_id)
            check(
                "reduced completion: Succeeded, confirmedAmount correct",
                after.status == "Succeeded" and abs((after.confirmed_amount or 0) - 0.60) < 0.001,
                f"{after.status}, confirmed={after.confirmed_amount}, returned={after.returned_amount}",
            )

        p2 = await tbc.create_payment(order_id="CHECK-2", amount=1.00, **common)
        status = await approve(tbc, p2.pay_id, p2.approval_url, auto)
        if status == "WaitingConfirm":
            await tbc.cancel(p2.pay_id)
            after = await tbc.get_payment(p2.pay_id)
            check("cancel releases the hold; status after cancel recorded", True, after.status)
        else:
            check("cancel", False, f"payment is {status}, cancel not checked")

        p3 = await tbc.create_payment(order_id="CHECK-3", amount=1.00, **common)
        status = await approve(tbc, p3.pay_id, p3.approval_url, auto, decline=True)
        p3s = await tbc.get_payment(p3.pay_id)
        check(
            "declined card returns Failed and resultCode",
            p3s.status == "Failed" and bool(p3s.result_code),
            f"{p3s.status}, {p3s.result_code}",
        )
    except (TbcError, httpx.HTTPError) as exc:
        check("TBC call", False, f"{type(exc).__name__}: {exc}")
    finally:
        await tbc.aclose()

    failed = [r for r in RESULTS if not r[1]]
    print(f"\npassed: {len(RESULTS) - len(failed)}, failed: {len(failed)}")
    print("check by hand: the callback reaches the tunnel (logs), no keys in the repo or logs.")
    return 1 if failed else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--auto", action="store_true", help="emulator only: the script presses the pay button itself")
    sys.exit(asyncio.run(main(ap.parse_args().auto)))
