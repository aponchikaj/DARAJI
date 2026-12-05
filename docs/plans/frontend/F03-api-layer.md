# F03 API layer Implementation Plan (DONE)

> **For agentic workers:** this task is implemented. The file records what was built and how it was verified, so later tasks know the interfaces.

**Goal:** typed, validated boundary to the backend: one function per route, one Zod schema per response, Query hooks with polling.

**Architecture:** `request(path, schema, init)` fetches `/api/...`, parses JSON, throws `ApiError` on HTTP / network / schema failure, else returns `schema.parse(body)`. `api.*` wraps every route of `orchestrator/app.py`. Hooks in `hooks.ts` own query keys, polling intervals and cache updates. UI-only state in Zustand.

**Tech Stack:** Zod 4, TanStack Query 5, Zustand 5, Vitest 5.1.

**Spec:** `README.md` section 2 (API map) and 3 (findings G4, G9); backend `contracts.py`, `orchestrator/app.py`, `agent/shopper.py`, `audit/log.py`, `ap2/bundle.py`.

## Files

| File | Responsibility |
| --- | --- |
| `frontend/src/api/schemas.ts` | Zod schemas + inferred types: `OrderState`, `MandateTerms`, `OpenMandate`, `CheckoutClaims`, `Decision`/`RuleResult`, `Verdict`, `SettlementAction`, `OrderView` (order minus JWTs + `receipts_count`), `Health`, `Comparison`/`CompareItem`, `AgentStep`, `ChatEvent` (known types + loose fallback), `ChatReply`, `StepsPage`, `PhotosResult`, `AuditEntry`/`AuditPage`, `EvidenceBundle`, `DemoResetResult`; `TERMINAL_STATES`, `RULE_CODES`, `HumanAction`, `DemoTimer`, `MandateTermsInput`. |
| `frontend/src/api/client.ts` | `API_BASE` (`VITE_API_BASE_URL` or `/api`), `ApiError(kind, status, message, step?)`, `errorMessage(body, status)`, `buildUrl(path, query)`, `request(path, schema, init)`. |
| `frontend/src/api/endpoints.ts` | `api` object, one function per route (table in README section 2). |
| `frontend/src/api/hooks.ts` | `qk` query keys, `useHealth`, `useOrders`, `useOrder`, `useMandate`, `useCompare`, `useBundle`, `useAudit` (incremental `after_seq`), `useVerifyAudit`, `useChatSteps`, all mutations; pure helpers `isSettled`, `mergeAudit`, `mergeSteps`. |
| `frontend/src/api/queryClient.ts` | `createQueryClient()`: mutation errors toast (unless `meta.silent`), polling errors toast once data exists, no retry on 4xx. |
| `frontend/src/api/fixtures.ts` | Sample responses typed as schema inputs (for building screens without a backend and for tests). |
| `frontend/src/store/ui.ts` | `useUi`: `sessionId`, `currentMandateId`, `currentOrderId`, `demoToolbarOpen` + setters, `resetSession()`. |
| `frontend/src/api/*.test.ts` | `schemas.test.ts`, `client.test.ts`, `hooks.test.ts`, `contracts.test.ts` (reads `backend/.../contracts.py`, fails on enum drift), `live.test.ts` (skipped unless `LIVE_API=1`). |
| `frontend/tsconfig.test.json`, `tsconfig.app.json`, `tsconfig.json` | Tests type-checked separately with `node` types. |
| `frontend/package.json` | `vitest` devDependency, `"test": "vitest run"`. |

## Interfaces later tasks rely on

```ts
import { api } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import { useOrder, useApprove, ... , isSettled, qk } from '@/api/hooks'
import type { OrderView, Decision, RuleResult, Verdict, AgentStep, ChatEvent, CompareItem, AuditEntry } from '@/api/schemas'
import { useUi } from '@/store/ui'
import { createQueryClient } from '@/api/queryClient'
```

- Every order mutation writes the returned order into `qk.order(id)`, invalidates `orders` and `audit`, and sets `useUi.currentOrderId`.
- `useChat` sets `currentMandateId` from `reply.mandate_id` and `currentOrderId` from a `decision` event.
- `useDemoReset` clears every cached query except health and starts a new chat session id.

## Verification (run 2026-12-05)

- [x] `npm test`: 4 files, 39 tests pass; live file skipped.
- [x] `npm run build` passes (includes `tsconfig.test.json`). `npm run lint`: 0 errors (3 pre-existing shadcn warnings).
- [x] Live: `cd backend && LLM_PROVIDER=mock ./run.sh`, then `cd frontend && LIVE_API=1 VITE_API_BASE_URL=http://localhost:8000/api npx vitest run live`: 4 pass. Path: create + sign mandate -> compare -> purchase (P9 -> APPROVAL_PENDING) -> approve -> emulator pay -> refresh (HELD, WaitingConfirm) -> deliver -> photo with `DARAJI:minor` marker -> `offer_discount` -> accept -> `PARTIAL_CAPTURED`. Audit chain ok, bundle parses, 404 maps to `ApiError`, chat steps 503 under mock LLM.

## Keeping it in sync

When `contracts.py` changes: run `npm test` (contracts test fails on enum drift), update `schemas.ts`, then rerun the live test.
