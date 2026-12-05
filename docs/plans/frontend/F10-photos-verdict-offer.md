# F10 Delivery photos + inspector verdict + 15% offer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** After delivery the user either confirms "all good" or uploads photos; the inspector decides in seconds and the money follows (demo step 4, Checkpoint B).

**Architecture:** Visible when the current order is HELD or INSPECTING. `useUploadPhotos` posts multipart (`files[]`, `complaint`) and returns `{ order, verdict, action }`. A pure mapper turns `action.kind` into the next UI state: `capture_full` / `release` / `capture_partial` (done), `offer_discount` (offer card -> `useAnswerOffer`), `ask_more_evidence` (show `verdict.missing_evidence_ka`, allow another upload; backend allows 2 tries), `human_review` (sent to the console, F11).

**Tech Stack:** native `<input type="file" accept="image/*" capture="environment" multiple>`, drag and drop, `URL.createObjectURL` previews, shadcn card/button/progress/alert.

**Spec:** backend `Daraji.submit_photos`, `answer_offer`, `confirm_ok`, `policy/settlement.py`, `agent/inspector.py`; `README.md` finding G7; ClickUp F10.

## Global Constraints

- Upload allowed only in HELD / INSPECTING without `pending_offer`; max 8 MB per photo (backend 413). Check size client-side first.
- Not delivered yet -> backend records fraud signal `order_not_delivered`. In the demo, the "mark delivered" button (`useDemoDeliver`) comes first.
- Demo photos: `backend/demo_assets/` (MockInspector reads a `DARAJI:<preset>` marker in the bytes).

---

### Task 1: `nextStep(result)` (pure, tested)

**Files:**
- Create: `frontend/src/features/inspection/next-step.ts`, `frontend/src/features/inspection/next-step.test.ts`

**Interfaces:**
- Produces: `type InspectionView = { kind: "done" | "offer" | "more_evidence" | "human"; title: string; amount?: number; asks?: string[] }`; `nextStep(r: PhotosResult): InspectionView`.

- [ ] **Step 1: Failing test**

```ts
import { describe, expect, it } from "vitest";
import { PhotosResult } from "@/api/schemas";
import { photosResultFixture } from "@/api/fixtures";
import { nextStep } from "./next-step";

const base = PhotosResult.parse(photosResultFixture);
const withAction = (kind: PhotosResult["action"]["kind"], extra = {}) => ({ ...base, action: { ...base.action, kind, ...extra } });

describe("nextStep", () => {
  it("minor -> 15% offer with amount", () => expect(nextStep(base)).toMatchObject({ kind: "offer", amount: 160.65 }));
  it("unclear -> asks for specific shots", () => {
    const r = { ...withAction("ask_more_evidence"), verdict: { ...base.verdict!, evidence_quality: "unclear" as const, missing_evidence_ka: ["ფოტო ზემოდან"] } };
    expect(nextStep(r)).toEqual(expect.objectContaining({ kind: "more_evidence", asks: ["ფოტო ზემოდან"] }));
  });
  it("fraud -> human", () => expect(nextStep(withAction("human_review")).kind).toBe("human"));
  it.each(["capture_full", "capture_partial", "release"] as const)("%s -> done", (k) => expect(nextStep(withAction(k)).kind).toBe("done"));
});
```

- [ ] **Step 2-4:** implement (titles from `S.inspection.*`), PASS, commit.

### Task 2: Delivery panel

**Files:**
- Create: `frontend/src/features/inspection/delivery-panel.tsx`, `photo-dropzone.tsx`, `verdict-card.tsx`, `offer-card.tsx`
- Modify: `frontend/src/pages/home-page.tsx`

- [ ] **Step 1:** HELD and not delivered: info "waiting for delivery" + demo button "mark delivered" (`useDemoDeliver`, shown when demo toolbar is open or always in the demo build).
- [ ] **Step 2:** HELD and delivered: two choices: "all good, pay the merchant" (`useConfirmOk` -> CAPTURED) and "there is a problem" -> `PhotoDropzone` + complaint textarea.
- [ ] **Step 3:** `PhotoDropzone`: click, drag/drop, mobile camera; previews with remove; rejects > 8 MB and non-images inline; submit -> `upload.mutate({ orderId, files, complaint })`; progress state "inspector is looking..." while pending.
- [ ] **Step 4:** `VerdictCard`: product match, damage, evidence quality, confidence (percent + `Progress`), `findings_ka` bullets, `fraud_signals` (duplicate photo / repeat complaint / not delivered) as warning chips, resulting action in plain words.
- [ ] **Step 5:** `OfferCard` (`order.pending_offer != null`): "keep it with 15% off: pay X instead of Y" -> accept (`useAnswerOffer` accept true -> PARTIAL_CAPTURED) / decline (accept false -> HUMAN_REVIEW, the console decides); show returned amount from `moneyView` (F09).
- [ ] **Step 6:** More evidence: list `asks`, keep the dropzone open, counter "try 2 of 2"; human: "sent to human review" with link to `/review`.
- [ ] **Step 7: Verify** with `LLM_PROVIDER=mock` and `demo_assets`: T6 ok photo -> CAPTURED, T7 minor -> offer -> PARTIAL_CAPTURED, T8 broken -> RELEASED, T9 same photo on a second order -> HUMAN_REVIEW. Build + lint + test. Commit `Frontend: delivery photos, verdict and discount offer`.
