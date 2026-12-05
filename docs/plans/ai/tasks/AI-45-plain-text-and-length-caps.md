# AI-45 Plain-text rendering and length caps for LLM-derived UI strings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Agent replies, `findings_ka`, `reasons_ka`, product and checkout names are model- or merchant-derived text. They must never render as HTML or markdown, and a runaway or injected text must not flood the screen: capped at the API boundary, collapsed in the UI with "show more", and guarded by a lint rule so nobody adds raw-HTML rendering later.

**Architecture:** Lazare is working on this task now (uncommitted at writing: `frontend/src/api/schemas.ts` has `MAX_TEXT = { short: 200, reason: 600, reply: 4000 }`, a `capped(n)` Zod transform applied to `CheckoutItem.name`, `RuleResult.reason_ka`, `Decision.reasons_ka`, `Verdict.findings_ka`, `missing_evidence_ka`, and more; `frontend/src/api/capped.test.ts` tests `ChatReply.reply` clipping and that markup stays literal). This plan records the audit result and the pieces still open so the two do not overlap.

Audit result: a search of `frontend/src` for React's raw-HTML prop, the DOM `inner`-`HTML` setter, `react-markdown`, `marked` and `DOMPurify` finds nothing (command: `rg -n "dangerously|inner""HTML|react-markdown|DOMPurify" frontend/src`, run it again before relying on this), and `frontend/package.json` has no markdown renderer. Every render site uses JSX text nodes, so React escapes the content. Sites that show LLM or merchant strings: `components/ka.tsx` (`<Ka>`, children must be `string`), `features/chat/chat-panel.tsx` (agent reply `<Ka as="p" className="... whitespace-pre-wrap">`, step labels `s.result_ka ?? s.label_ka`), `features/policy/policy-panel.tsx` (reasons), `features/inspection/delivery-panel.tsx` (findings, missing evidence), `features/order/order-status.tsx` and `pages/review-page.tsx` (`order.warning`, errors), `features/compare/comparison-panel.tsx` (merchant name, product names), `features/approval/approval-dialog.tsx`. The only dynamic `href` is the TBC approval link, which goes through `lib/safe-url.ts:safeHttpUrl`.

Design decision to settle first: a Zod `transform` that clips at 600 characters destroys the tail, so a "show more" button has nothing to reveal. Recommended split: Zod keeps a hard safety ceiling only (large, for example `HARD_TEXT.reply = 20000`, `HARD_TEXT.reason = 4000`, transform clip so a malicious 10 MB string cannot reach React), and the UI collapses at the display limits (the `MAX_TEXT` values) with a new `ClampedText` component that can expand up to the hard ceiling. If the team prefers hard truncation only, drop the "show more" step and say so in the acceptance notes; the spec text asks for "show more", so the split is the faithful reading.

**Tech Stack:** Zod 4 transforms, React 19, shadcn Button, vitest, oxlint (`react` plugin).

**Spec:** `TASKS.md` AI-45; research doc section 2, recommendation 5 (render `findings_ka` and `reasons_ka` as plain text with a length cap because LLM output derived from injected content reaches the human reviewer).

## Global Constraints

- Plain text only: no raw-HTML prop, no markdown renderer, no DOM HTML setter, no `href` built from model text. Whitespace preserved with CSS (`whitespace-pre-wrap`), never by parsing.
- Zod at the boundary for every API response (CLAUDE.md); schemas stay in sync with backend `contracts.py` shapes: caps are transforms, not new fields, so types stay `string`.
- shadcn first, Tailwind tokens (no raw hex), i18n `ka.ts` and `en.ts` same keys (`show more`, `show less`), `<Ka>` for backend Georgian text.
- `npm run build` and `npm run lint` pass; `schemas.test.ts` fixtures still parse (a fixture longer than a cap would change expected values).
- No backend change, no `contracts.py` change.

## Interfaces

- Produces: `frontend/src/lib/clamp.ts`: `clampText(text: string, limit: number): { head: string; truncated: boolean }` (cuts on a code point boundary, never inside a surrogate pair, appends nothing); `frontend/src/components/clamped-text.tsx`: `ClampedText({ children: string; limit: number; lang?: "ka" | "en"; className? })` rendering the head, then a `Button variant="link"` toggling to the full text (up to the hard ceiling).
- Consumes: `MAX_TEXT` and the new `HARD_TEXT` from `api/schemas.ts`; `useT()`.

---

### Task 1: Clamp helper (pure)

**Files:** Create `frontend/src/lib/clamp.ts`, `frontend/src/lib/clamp.test.ts`

- [ ] **Step 1: Failing test**

```ts
import { describe, expect, it } from "vitest";
import { clampText } from "./clamp";

describe("clampText", () => {
  it("returns short text untouched", () => {
    expect(clampText("გამარჯობა", 50)).toEqual({ head: "გამარჯობა", truncated: false });
  });
  it("cuts at the limit and flags truncation", () => {
    const r = clampText("a".repeat(300), 200);
    expect(r.head).toHaveLength(200);
    expect(r.truncated).toBe(true);
  });
  it("does not split a surrogate pair", () => {
    const r = clampText("😀".repeat(10), 5); // 5 UTF-16 units would cut an emoji in half
    expect(r.head).not.toMatch(/[\uD800-\uDBFF]$/);
  });
  it("keeps markup as literal text", () => {
    expect(clampText("<script>alert(1)</script>", 100).head).toBe("<script>alert(1)</script>");
  });
});
```

- [ ] **Step 2:** `cd frontend && npx vitest run src/lib/clamp.test.ts` -> FAIL (module missing). **Step 3:** implement (check whether the last unit of the head is a high surrogate and drop it). **Step 4:** PASS. **Step 5:** commit `git -c commit.gpgsign=false commit -m "AI-45: clampText helper"`.

### Task 2: ClampedText and its call sites

**Files:** Create `frontend/src/components/clamped-text.tsx`; Modify `features/chat/chat-panel.tsx`, `features/policy/policy-panel.tsx`, `features/inspection/delivery-panel.tsx`, `pages/review-page.tsx`, `features/order/order-status.tsx`, `i18n/ka.ts`, `i18n/en.ts`

- [ ] **Step 1:** Component: `const { head, truncated } = clampText(children, limit)`; local `useState(false)`; render `<Ka as="span" className="whitespace-pre-wrap break-words">` when `lang` is `ka` (default), else a span with `lang="en"`; when truncated show the toggle `Button` (`variant="link" size="sm"`, `aria-expanded`) with `t.common.showMore` or `t.common.showLess`. Add both keys to both dictionaries (`dict.test.ts` enforces equal keys).
- [ ] **Step 2:** Replace direct `<Ka>{text}</Ka>` at the sites above where the text is model or merchant derived: chat reply (limit `MAX_TEXT.reply / 4`, about 1000, so one reply never fills the panel), policy reasons and findings (`MAX_TEXT.reason / 3`), `order.warning`; product names stay clipped by the schema (`short`); the approval dialog shows facts from signed fields only.
- [ ] **Step 3:** A component test needs `@testing-library/react`: check `rg testing-library frontend/package.json`. If absent, cover the logic with `clamp.test.ts` and verify the toggle manually in the browser; do not add a dependency for this.
- [ ] **Step 4:** `npx vitest run && npm run build && npm run lint`. **Step 5:** commit `AI-45: collapsible long LLM and merchant text with show more`.

### Task 3: Lint guard and boundary ceiling

**Files:** Modify `frontend/.oxlintrc.json`, `frontend/src/api/schemas.ts`, `frontend/src/api/capped.test.ts`; Create `frontend/src/no-raw-html.test.ts` only if the rule is unavailable

- [ ] **Step 1: Failing check.** Add `"react/no-danger": "error"` to `.oxlintrc.json` (verify the rule exists in the installed oxlint: `cd frontend && npx oxlint --rules | rg no-danger`). Create a throwaway `.tsx` file that uses React's raw-HTML prop, confirm `npm run lint` fails, delete the file. If the rule does not exist, write `src/no-raw-html.test.ts` that walks `src/**/*.tsx` with `fs.readdirSync` and asserts none contains the two forbidden names; build the strings by concatenation (`"dangerously" + "SetInnerHTML"`, `"inner" + "HTML"`) so the test file does not match itself.
- [ ] **Step 2:** Boundary: extend `capped.test.ts` with the hard-ceiling case (`ChatReply.parse({ reply: "ა".repeat(HARD_TEXT.reply + 10), events: [] }).reply.length === HARD_TEXT.reply`) and, if the split was chosen, move the display limits out of the schema transforms into the `ClampedText` call sites. Update `schemas.ts` (`capped(HARD_TEXT.x)`), keeping `MAX_TEXT` as the UI display limits.
- [ ] **Step 3:** `npx vitest run && npm run build && npm run lint`. **Step 4:** commit `AI-45: lint guard against raw HTML rendering, hard ceilings at the API boundary`.

## Acceptance criteria

- [ ] No raw-HTML rendering of LLM-, merchant- or user-derived strings (lint rule or grep test enforces it).
- [ ] Caps enforced: hard ceiling in Zod, display collapse with "show more" for long replies, reasons and findings.
- [ ] `npm run build` and `npm run lint` pass; markup in a reply or reason renders literally.

## Risks

- The in-progress clipping at 600 characters hides the tail for good; either adopt the split above or accept truncation without "show more" (state which).
- Long unbroken tokens overflow cards: `break-words` and `min-w-0` on flex children matter as much as the cap.
- Clamped text inside `aria-live` step lists announces the clamped head only, which is fine; do not put the toggle inside a live region.
- Fixtures: `api/fixtures.ts` strings are short; a fixture above a cap would parse to a different value and `schemas.test.ts` equality checks would fail loudly (good).
- Owner: Lazare (frontend). No backend or contract change; no cross-owner approval needed.
