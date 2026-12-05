# F04 Mandate form + signed confirmation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The user sees and signs the agent's authority (budget, categories, deadline, limits) before any purchase (demo step 1).

**Architecture:** Two entry points, one card. (a) Agent path: the shopper calls `propose_mandate`; `useChat` stores `currentMandateId`; `MandateCard` loads it with `useMandate` and shows a "sign" button. (b) Fallback without LLM: `MandateForm` (RHF + Zod) posts `createMandate`, then the same card. Signing = `useConfirmMandate({ mandateId, terms? })` -> status `active` + `jwt`.

**Tech Stack:** React Hook Form 7, `@hookform/resolvers/zod`, Zod 4, shadcn card/input/button/badge.

**Spec:** `README.md` finding G5; backend `MandateTerms` (`contracts.py`), `Daraji.propose_mandate/confirm_mandate`; ClickUp F04.

## Global Constraints

- No "item request" field: `MandateTerms` has `description_ka` for the human summary; the actual request goes to the agent in chat.
- Validation messages in Georgian (through `S` dictionary, rendered with `<Ka>`).

---

### Task 1: Form schema (pure, tested)

**Files:**
- Create: `frontend/src/features/mandate/mandate-form-schema.ts`, `frontend/src/features/mandate/mandate-form-schema.test.ts`

**Interfaces:**
- Produces: `mandateFormSchema` (Zod), `type MandateForm = z.infer<...>`, `toTerms(form): MandateTermsInput`, `defaultMandateForm(today: Date): MandateForm`.

- [ ] **Step 1: Failing test**

```ts
import { describe, expect, it } from "vitest";
import { defaultMandateForm, mandateFormSchema, toTerms } from "./mandate-form-schema";

const today = new Date("2026-12-05T10:00:00Z");

describe("mandate form", () => {
  it("defaults to 300 GEL, headphones, a week ahead", () => {
    const f = defaultMandateForm(today);
    expect(f).toMatchObject({ max_amount: 300, categories: ["headphones"], deadline: "2026-12-12" });
  });
  it("rejects auto_approve_limit above max_amount", () => {
    const r = mandateFormSchema.safeParse({ ...defaultMandateForm(today), auto_approve_limit: 400 });
    expect(r.success).toBe(false);
  });
  it("rejects a past deadline", () => {
    const r = mandateFormSchema.safeParse({ ...defaultMandateForm(today), deadline: "2026-12-01" });
    expect(r.success).toBe(false);
  });
  it("maps to MandateTermsInput with GEL", () => {
    expect(toTerms(defaultMandateForm(today)).currency).toBe("GEL");
  });
});
```

- [ ] **Step 2:** run -> FAIL.
- [ ] **Step 3: Implement**

```ts
import { z } from "zod";
import type { MandateTermsInput } from "@/api/schemas";

const isoDay = (d: Date) => d.toISOString().slice(0, 10);

export const mandateFormSchema = z
  .object({
    max_amount: z.number({ error: "მიუთითე თანხა" }).positive("თანხა დადებითი უნდა იყოს").max(5000),
    categories: z.array(z.enum(["headphones", "accessories"])).min(1, "აირჩიე კატეგორია"),
    deadline: z.string().regex(/^\d{4}-\d{2}-\d{2}$/),
    auto_approve_limit: z.number().min(0),
    auto_refund_limit: z.number().min(0),
    require_cashback: z.boolean(),
    description_ka: z.string().max(200),
  })
  .refine((f) => f.auto_approve_limit <= f.max_amount, {
    path: ["auto_approve_limit"],
    message: "ავტომატური ლიმიტი ბიუჯეტზე მეტი ვერ იქნება",
  })
  .refine((f) => f.deadline >= isoDay(new Date()), { path: ["deadline"], message: "ვადა წარსულშია" });

export type MandateForm = z.infer<typeof mandateFormSchema>;

export function defaultMandateForm(today: Date): MandateForm {
  return {
    max_amount: 300,
    categories: ["headphones"],
    deadline: isoDay(new Date(today.getTime() + 7 * 86_400_000)),
    auto_approve_limit: 150,
    auto_refund_limit: 300,
    require_cashback: false,
    description_ka: "უსადენო ყურსასმენი ფასდაკლებით",
  };
}

export const toTerms = (f: MandateForm): MandateTermsInput => ({ ...f, currency: "GEL" });
```

The past-deadline refine reads the real clock; the test date `2026-12-01` is in the past on any run after the hackathon start, which is fine.

- [ ] **Step 4:** PASS. Commit.

### Task 2: `MandateForm` and `MandateCard`

**Files:**
- Create: `frontend/src/features/mandate/mandate-form.tsx`, `frontend/src/features/mandate/mandate-card.tsx`
- Modify: `frontend/src/pages/home-page.tsx`

**Interfaces:**
- Consumes: `useCreateMandate`, `useConfirmMandate`, `useMandate`, `useUi((s) => s.currentMandateId)`.
- Produces: `<MandateForm onCreated?>`, `<MandateCard mandateId>`.

- [ ] **Step 1:** `MandateForm`: `useForm<MandateForm>({ resolver: zodResolver(mandateFormSchema), defaultValues: defaultMandateForm(new Date()) })`; number inputs with `valueAsNumber`; category checkboxes; submit -> `createMandate.mutate(toTerms(values))`. Errors under each field with `<Ka>`.
- [ ] **Step 2:** `MandateCard`: rows for every term (GEL formatted with `Intl.NumberFormat("ka-GE", { style: "currency", currency: "GEL" })`), status badge (`draft` -> "ხელმოწერას ელოდება", `active` -> "ხელმოწერილია"). Draft: primary button "ხელმოწერა" -> `confirm.mutate({ mandateId })`. Active: show `jwt` short hash (first 12 chars of `jwt.split(".")[2]`) in a mono badge with a tooltip "ES256, user key".
- [ ] **Step 3:** HomePage: if `currentMandateId` -> `MandateCard`, else `MandateForm` behind a "fill manually" disclosure next to the chat (F05).
- [ ] **Step 4: Verify** backend with `LLM_PROVIDER=mock`: fill form -> draft card -> sign -> `active`, short hash visible; `/api/audit` shows `mandate_confirmed`. Build + lint + test.
- [ ] **Step 5:** Commit `Frontend: mandate form and signed mandate card`.
