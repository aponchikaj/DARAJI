# F14 Motion polish (GSAP) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make state changes readable (a rule flips red, money moves from held to captured) without slowing the demo. First to cut.

**Architecture:** One hook per moment, each `useGSAP` with a `scope` ref and `dependencies`, inside `gsap.matchMedia()` so `prefers-reduced-motion: reduce` gets no movement (opacity only or nothing). Motion spec (durations, easing) comes from DS09.

**Tech Stack:** `gsap` 3, `@gsap/react` (`useGSAP`).

**Spec:** `CLAUDE.md` (GSAP only via `useGSAP` with scope and cleanup; reduced motion); ClickUp F14, DS09.

## Global Constraints

- Animate `transform` and `opacity` only. No layout properties.
- Every animation finishes in <= 400 ms; nothing blocks input.

---

### Task 1: Shared setup

**Files:**
- Create: `frontend/src/lib/motion.ts`

- [ ] **Step 1:**

```ts
import gsap from "gsap";
import { useGSAP } from "@gsap/react";

gsap.registerPlugin(useGSAP);

export const MOTION = { fast: 0.18, base: 0.28, stagger: 0.04, ease: "power2.out" } as const;
export const REDUCED = "(prefers-reduced-motion: reduce)";
export const FULL = "(prefers-reduced-motion: no-preference)";
export { gsap, useGSAP };
```

### Task 2: Moments

**Files:**
- Modify: `features/policy/policy-panel.tsx`, `features/chat/step-list.tsx`, `features/order/order-status.tsx`, `features/audit/audit-table.tsx`, `app/layout.tsx`

- [ ] **Step 1: Policy stagger** (dependency: `decision` identity):

```tsx
const scope = useRef<HTMLDivElement>(null);
useGSAP(() => {
  const mm = gsap.matchMedia();
  mm.add(FULL, () => {
    gsap.from("[data-rule]", { y: 6, opacity: 0, duration: MOTION.base, stagger: MOTION.stagger, ease: MOTION.ease });
  });
  return () => mm.revert();
}, { scope, dependencies: [decision], revertOnUpdate: true });
```

- [ ] **Step 2:** chat step entrance (new `[data-step]` only: track last animated `i`), timeline progress (scaleX of the progress bar to the current index), held -> captured money count-up (`gsap.to(obj, { value })` updating text, reduced motion: set final value), new audit rows highlight (background opacity pulse via a token color class).
- [ ] **Step 3:** page-load reveal of the header and main column (once).
- [ ] **Step 4: Verify** DevTools Performance on the demo laptop: no long tasks > 50 ms from animation; macOS "Reduce motion" on -> no movement. Build + lint + test. Commit `Frontend: GSAP motion, reduced-motion safe`.
