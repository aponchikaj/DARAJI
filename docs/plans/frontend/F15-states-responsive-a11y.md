# F15 States, responsive, accessibility + gates Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Nothing breaks on stage: every screen has loading / empty / error states, works at 375 px and desktop, is keyboard and screen-reader usable, and the build gates are green.

**Architecture:** One `<QueryState query>` helper for loading (skeleton) / error (alert + retry) / empty; one `BackendDownBanner` driven by `useHealth().isError`; a checklist walk of the 6 demo steps on both viewports.

**Tech Stack:** shadcn skeleton/alert, Playwright MCP or Chrome for viewport screenshots, `accessibility-audit` skill.

**Spec:** ClickUp F15; global design workflow Review set.

---

### Task 1: Shared state components

**Files:**
- Create: `frontend/src/components/query-state.tsx`, `frontend/src/components/backend-down-banner.tsx`
- Modify: `frontend/src/app/layout.tsx`

- [ ] **Step 1:** `QueryState<T>({ query, empty?, skeleton?, children: (data: T) => ReactNode })`: `isPending` -> skeleton; `isError` -> `Alert` with `error.message` (`<Ka>`) and "retry" (`query.refetch()`); empty predicate -> empty slot.
- [ ] **Step 2:** `BackendDownBanner`: when `useHealth().isError`, sticky destructive bar "server unreachable, retrying"; when `audit_chain_ok === false`, a red bar "audit chain broken at #N".
- [ ] **Step 3:** Replace ad-hoc loading code in F04-F13 screens with `QueryState`.

### Task 2: Responsive + a11y pass

- [ ] **Step 1:** At 375, 768, 1280 px screenshot `/`, `/review`, `/audit` in each order state (use fixtures or live backend). No horizontal scroll (`document.documentElement.scrollWidth <= innerWidth`).
- [ ] **Step 2:** Keyboard only: complete demo steps 1-6 (Tab order, visible focus ring, dialogs trap focus, Escape closes).
- [ ] **Step 3:** Run the `accessibility-audit` skill; fix contrast (4.5:1 text), `aria-label` on icon buttons, `lang="ka"` on every Georgian node (`<Ka>`), `aria-live="polite"` for step list and order status.
- [ ] **Step 4:** Gates: `npm run build && npm run lint && npm test` green; record the command output in the PR description.
- [ ] **Step 5:** Commit `Frontend: loading/empty/error states, responsive and a11y fixes`.
