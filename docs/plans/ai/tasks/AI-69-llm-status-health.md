# AI-69 LLM status in /api/health and a header indicator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Operators and judges can see at a glance whether the agent runs on Gemini, on the Groq backup (breaker open or last answer from the backup), or is off.

**Architecture:** `GET /api/health` in `orchestrator/app.py` returns `llm` (provider name) and `llm_fallback` today. Add `llm_status` built by a new pure helper `llm_status(llm)` in `agent/llm.py` that reads the live object: for `FallbackLLM` (`primary`, `backup`, `breaker_open` property, `last_provider`, `last_model`, `fallbacks`), for a single provider (`provider`, `model`), and for `None` (mock mode, `shopper is None`). `health()` passes `shopper.llm if shopper else None`. Frontend: `Health` Zod schema, a header chip component `components/llm-chip.tsx` placed next to `language-switch.tsx` in the header (`app/` shell), strings in `i18n/ka.ts` + `en.ts`. `useHealth` already polls every 10 s.

**Tech Stack:** pytest-asyncio (`h` harness, `FallbackLLM` with stub providers and an injected clock), Zod 4, vitest, shadcn `Badge` + `Tooltip`, lucide-react.

**Spec:** tasks.json AI-69 (depends AI-04, done). `FallbackLLM.breaker_open` is a property; `last_provider` is set after each call.

## Global Constraints

- `llm_status` exposes provider and model names only: no keys, no base URLs, no prompt text.
- Health must stay cheap and never call a provider (no probe request): it reads in-memory fields.
- Existing fields (`llm`, `llm_fallback`, `payments_enabled`, `audit_chain_ok`) are unchanged; `llm_status` is additive.
- Frontend: shadcn first, Tailwind tokens, Zod at the boundary, ka + en same keys, `npm run build && npm run lint && npm test`. The chip is informational, not an alert: it must not use `role="alert"`.

## Files

- Modify: `backend/src/daraji_backend/agent/llm.py` (new `llm_status`), `backend/src/daraji_backend/orchestrator/app.py` (`health`)
- Create: `backend/tests/test_llm_status.py`
- Modify: `frontend/src/api/schemas.ts` (`LlmStatus`, `Health`), `fixtures.ts`, `schemas.test.ts`
- Create: `frontend/src/components/llm-chip.tsx`, `frontend/src/components/llm-chip-state.ts`, `llm-chip-state.test.ts`
- Modify: the header file that renders `LanguageSwitch` (find with `rg -n "LanguageSwitch" frontend/src`), i18n files

## Interfaces

- Produces: `llm_status(llm) -> {"primary": str|None, "backup": str|None, "breaker_open": bool, "last_provider": str|None, "fallbacks": int}` where provider strings are `"gemini"`, `"groq"`, `"anthropic"` or `None`.
- Produces (frontend): `chipState(h: Health): "primary" | "backup" | "off"`.

---

### Task 1: Backend failing test

- [ ] **Step 1: `backend/tests/test_llm_status.py`**

```python
"""AI-69: /api/health.llm_status shows which provider answers and whether the breaker is open."""

from __future__ import annotations

from types import SimpleNamespace as NS

from daraji_backend.agent.llm import FallbackLLM, llm_status
from daraji_backend.agent.shopper import Shopper
from daraji_backend.orchestrator.app import create_app

import httpx


def stub(provider, model):
    return NS(provider=provider, model=model)


def test_helper_for_mock_single_and_fallback():
    assert llm_status(None) == {
        "primary": None, "backup": None, "breaker_open": False, "last_provider": None, "fallbacks": 0,
    }
    one = llm_status(stub("gemini", "gemini-3.5-flash-lite"))
    assert one["primary"] == "gemini" and one["backup"] is None and one["breaker_open"] is False
    fb = FallbackLLM(stub("gemini", "g"), stub("groq", "q"), failures=1, cooldown=30, clock=lambda: 100.0)
    s = llm_status(fb)
    assert (s["primary"], s["backup"], s["breaker_open"], s["fallbacks"]) == ("gemini", "groq", False, 0)
    fb._record_outage()  # one failure opens the breaker (failures=1); the clock is frozen
    fb.last_provider, fb.fallbacks = "groq", 2
    s = llm_status(fb)
    assert s["breaker_open"] is True and s["last_provider"] == "groq" and s["fallbacks"] == 2


async def test_health_reports_status_in_mock_and_with_a_shopper(h):
    body = (await h.api.get("/api/health")).json()
    assert body["llm_status"]["primary"] is None and body["llm_status"]["breaker_open"] is False

    fb = FallbackLLM(stub("gemini", "g"), stub("groq", "q"), failures=1, cooldown=30, clock=lambda: 0.0)
    fb._record_outage()
    app = create_app(h.service, Shopper(h.service, fb), run_background=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        st = (await c.get("/api/health")).json()["llm_status"]
    assert st == {"primary": "gemini", "backup": "groq", "breaker_open": True, "last_provider": None, "fallbacks": 0}
    assert "key" not in str(st).lower()
```

- [ ] **Step 2:** `cd backend && uv run pytest -q tests/test_llm_status.py 2>&1 | tail -n 10` -> ImportError `llm_status`.

### Task 2: Backend implementation

- [ ] **Step 1: `agent/llm.py`**, after `FallbackLLM`:

```python
def llm_status(llm: Any) -> dict[str, Any]:
    """AI-69: what /api/health shows about the LLM. Reads attributes only; never calls a provider."""
    if llm is None:
        return {"primary": None, "backup": None, "breaker_open": False, "last_provider": None, "fallbacks": 0}
    if isinstance(llm, FallbackLLM):
        return {
            "primary": getattr(llm.primary, "provider", None),
            "backup": getattr(llm.backup, "provider", None),
            "breaker_open": llm.breaker_open,
            "last_provider": llm.last_provider or None,
            "fallbacks": llm.fallbacks,
        }
    provider = getattr(llm, "provider", None)
    return {"primary": provider, "backup": None, "breaker_open": False, "last_provider": provider, "fallbacks": 0}
```

(For a single provider `last_provider` is its own name: the UI chip then shows "primary".)
- [ ] **Step 2: `app.py`** import `llm_status` and add to `health()`: `"llm_status": llm_status(shopper.llm if shopper else None),`.
- [ ] **Step 3:** run the new test, `tests/test_llm_groq.py tests/test_kill_switch_api.py`, full suite, ruff. Commit `Backend: llm_status in /api/health (AI-69)`.

### Task 3: Frontend, failing test first

- [ ] **Step 1: `frontend/src/components/llm-chip-state.test.ts`**

```ts
import { describe, expect, it } from "vitest";
import { chipState } from "./llm-chip-state";

const base = { status: "ok", ok: true, payment_mode: "emulator", tbc_base_url: "x", llm: "gemini", audit_chain_ok: true, audit_broken_at: null };
const st = (o = {}) => ({ primary: "gemini", backup: "groq", breaker_open: false, last_provider: "gemini", fallbacks: 0, ...o });

describe("chipState", () => {
  it("is off in mock mode", () => expect(chipState({ ...base, llm: "mock", llm_status: st({ primary: null }) })).toBe("off"));
  it("is primary when the breaker is closed", () => expect(chipState({ ...base, llm_status: st() })).toBe("primary"));
  it("is backup when the breaker is open", () => expect(chipState({ ...base, llm_status: st({ breaker_open: true }) })).toBe("backup"));
  it("is backup when the last answer came from the backup", () => expect(chipState({ ...base, llm_status: st({ last_provider: "groq" }) })).toBe("backup"));
  it("falls back to llm when llm_status is missing (old backend)", () => expect(chipState({ ...base })).toBe("primary"));
});
```

- [ ] **Step 2:** FAIL. **Step 3:** `schemas.ts`: `export const LlmStatus = z.object({ primary: z.string().nullable(), backup: z.string().nullable(), breaker_open: z.boolean(), last_provider: z.string().nullable(), fallbacks: z.number().int() }); ` and in `Health`: `llm_status: LlmStatus.optional()`. `llm-chip-state.ts`:

```ts
import type { Health } from "@/api/schemas";

export type ChipState = "primary" | "backup" | "off";
export function chipState(h: Health): ChipState {
  if (h.llm === "mock" || h.llm_status?.primary === null) return "off";
  const s = h.llm_status;
  if (s && s.backup && (s.breaker_open || s.last_provider === s.backup)) return "backup";
  return "primary";
}
```

- [ ] **Step 4: component.** `llm-chip.tsx`: `useHealth()`; `Badge` variants: primary `secondary` with the provider name ("Gemini"), backup `outline` with the `triangle-alert` icon and text `t.llm.backup` ("სარეზერვო: Groq" / "Backup: Groq"), off `outline` muted "LLM გამორთულია" / "LLM off"; `Tooltip` content: model names, `fallbacks` count, breaker state. Hide while `health.isPending`. Keys `llm.primary`, `llm.backup`, `llm.off`, `llm.breakerOpen`, `llm.fallbacks` in both dictionaries. Place next to the language switch.
- [ ] **Step 5: Verify**: backend with `LLM_FAULT_INJECT=429 LLM_FALLBACK_PROVIDER=groq` shows the backup chip after one chat message (breaker needs `LLM_BREAKER_FAILURES` outages; `last_provider` flips on the first backup answer); mock mode shows "LLM off". `npm run build && npm run lint && npm test`. Commit `Frontend: LLM status chip in the header (AI-69)`.

## Acceptance

- Breaker open -> chip shows backup; mock -> "LLM off"; healthy -> provider name. Zod validates `llm_status`; old backends without it still render.
- `llm_status` contains no secrets; `/api/health` stays free of provider calls.

## Risks

- `last_provider` only updates after a call: right after a restart the chip shows "primary" even if Gemini is down, until the first chat. Acceptable; the breaker flips the chip as soon as it opens.
- The Inspector may hold a different `FallbackLLM` (vision model): this status describes the Shopper's. State that in the tooltip ("agent"); inspector degradation is shown per verdict (AI-71).

## Owner notes

Fullstack P0. Do the backend half first; the frontend half lands in the same pass as AI-64 and AI-73 (all edit `schemas.ts`).
