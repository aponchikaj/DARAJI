# AI-71 Inspection detail API Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** For one order the UI can show not only the verdict but that "3/3 samples agreed" and, when the backup model answered, that a person decides.

**Architecture:** `Daraji._inspect` (`orchestrator/service.py`, around the `verdict` audit append) writes the audit entry `inspector/verdict` with `verdict.model_dump() | inspector.last_meta`. `LLMInspector.last_meta` (`agent/inspector.py`) holds `degraded`, `samples`, `agreement` (`"fine 3/3"`, `"single"`, ...), `prompt_sha`, `provider`, `model`. `MockInspector` has no `last_meta`, so mock verdicts carry none of those keys. A new route `GET /api/orders/{order_id}/inspection` in `orchestrator/app.py` reads the audit entries of the order (`service.audit.entries(order_id=...)`) and returns the latest `verdict` entry in a typed shape; unknown order -> 404 via `service._order`. No new storage. Frontend: `Inspection` Zod schema, `api.inspection`, `useInspection(orderId, enabled)`, badges inside `VerdictCard` (`frontend/src/features/inspection/delivery-panel.tsx`).

**Tech Stack:** FastAPI, pytest (`h.service.audit.append` to seed, `h.held()` for a real order), Zod, TanStack Query, shadcn `Badge`/`Alert`.

**Spec:** tasks.json AI-71 (depends AI-57, done). A05 plan for the inspector meta.

## Global Constraints

- Response contains typed verdict fields and counts only. `findings_ka` / `missing_evidence_ka` are model text about the photo (Georgian, from the Inspector, not merchant text); render with `<Ka>` and `capped()`.
- `prompt_sha` and `model` are fine to expose; no photo paths, hashes or complaint text.
- Read-only; no state changes. Settlement still comes only through `Policy`/`settlement.py`; this route informs the UI.
- ka + en strings; shadcn first; Zod at the boundary; `npm run build && npm run lint && npm test`; ruff + pytest.

## Files

- Modify: `backend/src/daraji_backend/orchestrator/app.py`
- Create: `backend/tests/test_inspection_api.py`
- Modify: `frontend/src/api/schemas.ts`, `endpoints.ts`, `hooks.ts`, `fixtures.ts`, `contracts.test.ts`, `frontend/src/features/inspection/delivery-panel.tsx`, `i18n/ka.ts`, `en.ts`
- Create: `frontend/src/features/inspection/agreement.ts`, `agreement.test.ts`

## Interfaces

- `GET /api/orders/{order_id}/inspection` -> `{"order_id", "verdict": Verdict | null, "samples": int | null, "agreement": str | null, "degraded": bool, "provider": str | null, "model": str | null, "prompt_sha": str | null, "at": str | null}`; before any verdict `verdict: null, degraded: false`.
- Frontend: `agreementBadge(i: Inspection): {text: "3/3", tone: "ok" | "warn"} | null`.

---

### Task 1: Failing backend test

- [ ] **Step 1: `backend/tests/test_inspection_api.py`**

```python
"""AI-71: inspection detail = the latest verdict audit entry, typed."""

from __future__ import annotations

VERDICT = {
    "product_match": "match", "damage": "none", "evidence_quality": "clear", "confidence": 0.93,
    "findings_ka": ["ნივთი შეკვეთას ემთხვევა"], "missing_evidence_ka": [],
}


async def test_no_verdict_yet(h):
    order = await h.held()
    body = (await h.api.get(f"/api/orders/{order.order_id}/inspection")).json()
    assert body["order_id"] == order.order_id and body["verdict"] is None and body["degraded"] is False


async def test_returns_samples_agreement_and_provider_from_the_audit(h):
    order = await h.held()
    h.service.audit.append(order.order_id, "inspector", "verdict", VERDICT | {
        "degraded": False, "samples": 3, "agreement": "fine 3/3", "prompt_sha": "abc123", "provider": "gemini", "model": "m",
    })
    body = (await h.api.get(f"/api/orders/{order.order_id}/inspection")).json()
    assert body["verdict"]["confidence"] == 0.93 and body["verdict"]["damage"] == "none"
    assert (body["samples"], body["agreement"], body["degraded"]) == (3, "fine 3/3", False)
    assert (body["provider"], body["model"]) == ("gemini", "m") and body["at"]


async def test_latest_verdict_wins_and_degraded_is_flagged(h):
    order = await h.held()
    h.service.audit.append(order.order_id, "inspector", "verdict", VERDICT | {"samples": 3, "agreement": "fine 3/3", "degraded": False})
    h.service.audit.append(order.order_id, "inspector", "verdict", VERDICT | {
        "damage": "cannot_tell", "samples": 3, "agreement": "disagree", "degraded": True, "provider": "groq", "model": "q",
    })
    body = (await h.api.get(f"/api/orders/{order.order_id}/inspection")).json()
    assert body["degraded"] is True and body["provider"] == "groq" and body["verdict"]["damage"] == "cannot_tell"


async def test_mock_verdict_without_meta_still_parses(h):
    order = await h.held()
    h.service.audit.append(order.order_id, "inspector", "verdict", VERDICT)
    body = (await h.api.get(f"/api/orders/{order.order_id}/inspection")).json()
    assert body["samples"] is None and body["agreement"] is None and body["degraded"] is False


async def test_unknown_order_is_404(h):
    assert (await h.api.get("/api/orders/ORD-404/inspection")).status_code == 404
```

(`service._order` raises `ServiceError(..., 404)`.)

- [ ] **Step 2:** `cd backend && uv run pytest -q tests/test_inspection_api.py 2>&1 | tail -n 10` -> 404 failures.

### Task 2: Backend implementation

- [ ] **Step 1: `app.py`**

```python
    VERDICT_KEYS = ("product_match", "damage", "evidence_quality", "confidence", "findings_ka", "missing_evidence_ka")

    @app.get("/api/orders/{order_id}/inspection", tags=["orders"])
    async def inspection(order_id: str):
        """AI-71: latest Inspector verdict with its meta (samples, agreement, degraded, provider)."""
        service._order(order_id)  # unknown order -> ServiceError
        entries = [e for e in service.audit.entries(order_id=order_id, limit=500) if e["action"] == "verdict"]
        if not entries:
            return {"order_id": order_id, "verdict": None, "samples": None, "agreement": None, "degraded": False,
                    "provider": None, "model": None, "prompt_sha": None, "at": None}
        e = entries[-1]
        d = e["detail"]
        return {
            "order_id": order_id,
            "verdict": {k: d.get(k) for k in VERDICT_KEYS},
            "samples": d.get("samples"),
            "agreement": d.get("agreement"),
            "degraded": bool(d.get("degraded")),
            "provider": d.get("provider"),
            "model": d.get("model"),
            "prompt_sha": d.get("prompt_sha"),
            "at": e["ts"].isoformat() if hasattr(e["ts"], "isoformat") else e["ts"],
        }
```

- [ ] **Step 2:** tests pass; full suite; ruff. Commit `Backend: inspection detail route (AI-71)`.

### Task 3: Frontend, failing test first

- [ ] **Step 1: `agreement.test.ts`**

```ts
import { describe, expect, it } from "vitest";
import { Inspection } from "@/api/schemas";
import { agreementBadge } from "./agreement";

const mk = (o: object) => Inspection.parse({ order_id: "ORD-1", verdict: null, samples: null, agreement: null, degraded: false, provider: null, model: null, prompt_sha: null, at: null, ...o });

describe("agreementBadge", () => {
  it("shows 3/3 when all samples agree", () => expect(agreementBadge(mk({ samples: 3, agreement: "fine 3/3" }))).toEqual({ text: "3/3", tone: "ok" }));
  it("warns on disagreement", () => expect(agreementBadge(mk({ samples: 3, agreement: "disagree" }))?.tone).toBe("warn"));
  it("is null for a single mock verdict", () => expect(agreementBadge(mk({ samples: null }))).toBeNull());
  it("single sample is not a badge", () => expect(agreementBadge(mk({ samples: 1, agreement: "single" }))).toBeNull());
});
```

- [ ] **Step 2:** FAIL. **Step 3: implement.** `schemas.ts`: `Inspection = z.object({ order_id: z.string(), verdict: Verdict.nullable(), samples: z.number().int().nullable(), agreement: z.string().nullable(), degraded: z.boolean(), provider: z.string().nullable(), model: z.string().nullable(), prompt_sha: z.string().nullable(), at: z.string().nullable() })` (Verdict is the existing schema at `schemas.ts:119`; if the route returns fewer fields for a mock verdict keep them nullable-free: the route always returns all six keys). `agreement.ts`:

```ts
import type { Inspection } from "@/api/schemas";

export function agreementBadge(i: Inspection): { text: string; tone: "ok" | "warn" } | null {
  if (!i.samples || i.samples < 2 || !i.agreement) return null;
  const m = /(\d+)\/(\d+)/.exec(i.agreement);
  return m && m[1] === m[2] ? { text: `${m[1]}/${m[2]}`, tone: "ok" } : { text: `${m[1] ?? "?"}/${i.samples}`, tone: "warn" };
}
```

- [ ] **Step 4:** `api.inspection(orderId)`, `useInspection(orderId, enabled)` (enabled when the order is `INSPECTING`, `HUMAN_REVIEW` or has a verdict; invalidated by the existing photo mutation). In `VerdictCard` render: `Badge` "3/3 agreed" (`t.inspection.agreed`, tone ok -> default, warn -> outline + `TriangleAlert`) and when `degraded` an `Alert` (`t.inspection.backupNote`: "ბექაპ მოდელმა უპასუხა: საბოლოო გადაწყვეტილებას ადამიანი იღებს" / "The backup model answered: a person decides"). Both languages. Fixtures + `contracts.test.ts` entry.
- [ ] **Step 5: Verify** in the browser: deliver, upload a photo, badge matches `curl localhost:8000/api/audit?order_id=...` verdict entry; with `LLM_FORCE_FALLBACK=true` the backup note shows. `npm run build && npm run lint && npm test`. Commit `Frontend: agreement badge and backup note on the verdict (AI-71)`.

## Acceptance

- Badge equals the audit entry's `agreement`; degraded verdict shows the note; no verdict -> `verdict: null`; mock verdicts (no meta) render without badges.

## Risks

- `ts` is stored as text in `audit_log` (`audit/log.py`), so `at` is passed through as the stored string; the `isoformat` branch only covers fakes.
- `agreement` is a free string written by `aggregate()`: the regex only trusts `n/n`; unknown formats show no badge rather than a wrong one.
- `MockInspector` (demo without an LLM) never shows the badge: intended, and visible proof of the difference in the demo.

## Owner notes

Fullstack P0; backend half is 30 minutes. Do AI-73 right after so the live contract test covers it.
