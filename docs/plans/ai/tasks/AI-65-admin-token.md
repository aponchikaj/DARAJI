# AI-65 Admin token for /api/admin/* and /api/demo/* Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The kill switch and the demo buttons can only be used with the operator's token when one is configured; with no token configured the demo works exactly as today.

**Architecture:** Routes `POST /api/admin/payments` and `POST /api/demo/reset`, `/api/demo/orders/{id}/deliver`, `/api/demo/orders/{id}/fast-forward` live in `create_app` (`orchestrator/app.py`). Add `ADMIN_TOKEN: str = ""` to `Settings` (`config.py`) and a FastAPI dependency `require_admin` built inside `create_app` (it needs `service`) that compares the `X-Admin-Token` header with `secrets.compare_digest`. A wrong or missing token raises 401 and writes one audit entry `admin_auth_failed` (actor `orchestrator`, detail: path only, never the token). `GET /api/health` gains `admin_open: bool` (true when `ADMIN_TOKEN` is empty). Frontend: `frontend/src/api/client.ts` adds the header for `/admin` and `/demo` paths from `sessionStorage`; the operator enters the token in the kill-switch / demo toolbar dialog (`features/review/kill-switch.tsx`, demo toolbar).

**Tech Stack:** FastAPI `Depends`, pydantic-settings, pytest-asyncio (`h.api`, `h.service.s`), vitest for the client header, shadcn `Dialog`/`Input`.

**Spec:** tasks.json AI-65. Related existing test: `backend/tests/test_kill_switch_api.py`.

## Global Constraints

- Empty `ADMIN_TOKEN` keeps every existing test and the demo working (dev mode). `/api/health` reports it so it is visible.
- The token never appears in an audit entry, log line, response, `VITE_*` variable or the JS bundle; frontend keeps it only in `sessionStorage` (cleared with the tab).
- Compare with `secrets.compare_digest` on bytes (`.encode()`), so non-ASCII headers cannot raise.
- This gate protects operations; it is not user auth (README: "no user auth" stays true). The payment boundary is unchanged: Policy only.
- ruff, pytest, `npm run build && npm run lint && npm test`. New setting added to `backend/.env.example` in the same commit.

## Files

- Modify: `backend/src/daraji_backend/config.py`, `backend/.env.example`, `backend/src/daraji_backend/orchestrator/app.py`
- Create: `backend/tests/test_admin_token.py`
- Modify: `backend/tests/test_kill_switch_api.py` (no change expected; it runs with an empty token)
- Modify: `frontend/src/api/client.ts`, `client.test.ts`, `frontend/src/store/ui.ts` or a tiny `frontend/src/api/admin-token.ts`, `frontend/src/features/review/kill-switch.tsx`, i18n files, `schemas.ts` (`Health.admin_open`)

## Interfaces

- Produces: `Settings.ADMIN_TOKEN`; header `X-Admin-Token`; 401 `{"detail": "ადმინისტრატორის ტოკენი არასწორია"}`; `health.admin_open`; frontend `getAdminToken()/setAdminToken()`.
- Consumes: `service.audit.append(None, "orchestrator", "admin_auth_failed", {...})`.

---

### Task 1: Backend failing tests

- [ ] **Step 1: Create `backend/tests/test_admin_token.py`**

```python
"""AI-65: kill switch and demo buttons need X-Admin-Token when ADMIN_TOKEN is set."""

from __future__ import annotations

import pytest

PROTECTED = [
    ("post", "/api/admin/payments", {"enabled": True}),
    ("post", "/api/demo/orders/ORD-9999/deliver", {"damaged": False}),
    ("post", "/api/demo/orders/ORD-9999/fast-forward", {"timer": "auto_capture"}),
    ("post", "/api/demo/reset", None),
]


@pytest.fixture
def token(h):
    h.service.s.ADMIN_TOKEN = "s3cret-token"
    yield "s3cret-token"
    h.service.s.ADMIN_TOKEN = ""


async def test_open_when_token_is_empty(h):
    r = await h.api.post("/api/admin/payments", json={"enabled": True})
    assert r.status_code == 200
    assert (await h.api.get("/api/health")).json()["admin_open"] is True


@pytest.mark.parametrize(("method", "path", "body"), PROTECTED)
async def test_missing_or_wrong_token_is_401_and_audited(h, token, method, path, body):
    for headers in ({}, {"X-Admin-Token": "nope"}, {"X-Admin-Token": "სიტყვა"}):
        r = await getattr(h.api, method)(path, json=body, headers=headers)
        assert r.status_code == 401, (path, headers)
    audit = (await h.api.get("/api/audit")).json()["entries"]
    failed = [e for e in audit if e["action"] == "admin_auth_failed"]
    assert failed and all("s3cret" not in str(e["detail"]) and "nope" not in str(e["detail"]) for e in failed)


async def test_right_token_passes_and_health_is_closed(h, token):
    r = await h.api.post("/api/admin/payments", json={"enabled": True}, headers={"X-Admin-Token": token})
    assert r.status_code == 200
    health = (await h.api.get("/api/health")).json()
    assert health["admin_open"] is False


async def test_read_routes_stay_open(h, token):
    assert (await h.api.get("/api/orders")).status_code == 200
    assert (await h.api.get("/api/audit")).status_code == 200


async def test_repeated_failures_do_not_flood_the_audit(h, token):
    for _ in range(25):
        await h.api.post("/api/admin/payments", json={"enabled": True}, headers={"X-Admin-Token": "x"})
    entries = (await h.api.get("/api/audit")).json()["entries"]
    assert sum(e["action"] == "admin_auth_failed" for e in entries) <= 3
```

- [ ] **Step 2:** `cd backend && uv run pytest -q tests/test_admin_token.py 2>&1 | tail -n 15` -> FAIL (`ADMIN_TOKEN` has no effect, no `admin_open`).

### Task 2: Backend implementation

- [ ] **Step 1: `config.py`** near `PAYMENTS_ENABLED`: `ADMIN_TOKEN: str = ""  # X-Admin-Token for /api/admin/* and /api/demo/*; empty = open (dev only)`. `.env.example`: `ADMIN_TOKEN=` with a comment.
- [ ] **Step 2: `app.py`.** Imports `import secrets`, `import time`, `from fastapi import Depends`. Inside `create_app`, before the routes:

```python
    auth_audited: dict[str, float] = {}  # path -> last audit time: a bad-token loop must not flood the chain

    async def require_admin(request: Request) -> None:
        token = service.s.ADMIN_TOKEN
        if not token:
            return
        given = request.headers.get("x-admin-token", "")
        if secrets.compare_digest(given.encode(), token.encode()):
            return
        now = time.monotonic()
        if now - auth_audited.get(request.url.path, -60.0) >= 10.0:
            auth_audited[request.url.path] = now
            service.audit.append(None, "orchestrator", "admin_auth_failed", {"path": request.url.path})
        raise HTTPException(401, "ადმინისტრატორის ტოკენი არასწორია")
```

Add `dependencies=[Depends(require_admin)]` to the four decorators (`@app.post("/api/admin/payments", dependencies=[Depends(require_admin)])`, same for the three demo routes). In `health()` add `"admin_open": not service.s.ADMIN_TOKEN`.

- [ ] **Step 3:** Run `uv run pytest -q tests/test_admin_token.py tests/test_kill_switch_api.py tests/test_demo_reset_db.py`, then the full suite and `uv run ruff check .`. Commit: `git -c commit.gpgsign=false commit -am "Backend: ADMIN_TOKEN guard for admin and demo routes (AI-65)"` (include the new test).

### Task 3: Frontend token handling

- [ ] **Step 1: Failing test in `client.test.ts`**

```ts
import { adminHeaders, setAdminToken } from "./admin-token";

it("adds X-Admin-Token only to /admin and /demo paths", () => {
  setAdminToken("abc");
  expect(adminHeaders("/admin/payments")).toEqual({ "X-Admin-Token": "abc" });
  expect(adminHeaders("/demo/reset")).toEqual({ "X-Admin-Token": "abc" });
  expect(adminHeaders("/orders")).toEqual({});
  setAdminToken("");
  expect(adminHeaders("/admin/payments")).toEqual({});
});
```

- [ ] **Step 2:** Create `frontend/src/api/admin-token.ts` (sessionStorage in try/catch, returns `{}` when empty or storage fails):

```ts
const KEY = "daraji.adminToken";
export function setAdminToken(v: string): void {
  try { v ? sessionStorage.setItem(KEY, v) : sessionStorage.removeItem(KEY); } catch { /* private mode */ }
}
export function getAdminToken(): string {
  try { return sessionStorage.getItem(KEY) ?? ""; } catch { return ""; }
}
export function adminHeaders(path: string): Record<string, string> {
  const t = getAdminToken();
  return t && (path.startsWith("/admin") || path.startsWith("/demo")) ? { "X-Admin-Token": t } : {};
}
```

In `client.ts` `request()` merge `...adminHeaders(path)` into the `headers` passed to `fetch`. Vitest runs in Node: guard `typeof sessionStorage === "undefined"` inside the try (the catch already covers a ReferenceError).
- [ ] **Step 3:** `Health.admin_open: z.boolean().optional()`. In `kill-switch.tsx` and the demo toolbar: on a 401 `ApiError` show an `Input type="password"` dialog "Operator token" (keys `admin.tokenTitle`, `admin.tokenLabel`, `admin.tokenSave`, `admin.tokenWrong`, ka + en), save with `setAdminToken`, retry once. When `health.admin_open` is true show nothing.
- [ ] **Step 4:** `npm run build && npm run lint && npm test 2>&1 | tail -n 15`; `rg -n "ADMIN" frontend/dist | head` must print nothing after a build. Commit `Frontend: operator token for admin and demo calls (AI-65)`.

## Acceptance

- Wrong or missing token -> 401, one audit entry per path per 10 s, token absent from the entry.
- `ADMIN_TOKEN=` empty -> all current tests pass untouched, `admin_open: true`.
- No token in the bundle.

## Risks

- A judge clicking demo buttons needs the token: put it in the demo script and keep `ADMIN_TOKEN` empty on the recorded run (health makes this explicit).
- `/api/orders/{id}/human` (human console capture/release) is intentionally not gated here: it is the human oversight path and its protection is the user-auth work after the hackathon. Say so in the README.
- `request.url.path` is a bounded set (4 routes + ids): `auth_audited` cannot grow without limit except via distinct `{order_id}` values; cap it at 256 keys with `if len(auth_audited) > 256: auth_audited.clear()`.

## Owner notes

Fullstack, P1: do after the P0 chain. Mention `ADMIN_TOKEN` in the README run section.
