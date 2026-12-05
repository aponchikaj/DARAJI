# F01 App shell Implementation Plan (DONE)

> **Status 2026-12-05:** implemented as below, with three changes: (1) no next-themes `ThemeProvider` for now: under React 19 it injects a `<script>` and logs a console error; dark mode returns with the DS03 tokens. (2) Added a `*` route (`NotFoundPage`) and a shared `PageHeader`. (3) Nav and titles use `<Ka>` + `S` from F02. Verified in Playwright at 375 px and 1280 px: no horizontal scroll, active nav highlight, status badge `emulator · mock` with backend up and "სერვერი მიუწვდომელია" with it down, no console errors besides the expected 502 when the backend is stopped.

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Vite starter with the app frame every screen lives in: providers, three routes, header with backend status, responsive layout.

**Architecture:** `main.tsx` mounts `<Providers>` (QueryClientProvider, ThemeProvider from next-themes, TooltipProvider, Toaster) around a react-router 7 data router. `AppLayout` renders the header and an `<Outlet/>`. Pages are empty stubs filled by later tasks.

**Tech Stack:** react-router 7 (`createBrowserRouter`, `RouterProvider` from `react-router`), TanStack Query, next-themes, shadcn sonner/tooltip.

**Spec:** `README.md` sections 1, 5; ClickUp F01. Visual details (logo, colors) come from DS03; this task ships neutral tokens and swaps them later.

## Global Constraints

- No raw hex in components; only tokens from `src/index.css`.
- Must render at 375 px without horizontal scroll.

---

### Task 1: Remove the starter and add providers

**Files:**
- Delete: `frontend/src/App.tsx`, `frontend/src/App.css`, `frontend/src/assets/hero.png`, `frontend/src/assets/react.svg`, `frontend/src/assets/vite.svg`
- Create: `frontend/src/app/providers.tsx`, `frontend/src/app/router.tsx`
- Modify: `frontend/src/main.tsx`

- [ ] **Step 1: Providers**

```tsx
// frontend/src/app/providers.tsx
import { QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
import { useState, type ReactNode } from "react";

import { createQueryClient } from "@/api/queryClient";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(createQueryClient);
  return (
    <QueryClientProvider client={client}>
      <ThemeProvider attribute="class" defaultTheme="system" enableSystem>
        <TooltipProvider delayDuration={200}>
          {children}
          <Toaster richColors position="top-center" />
        </TooltipProvider>
      </ThemeProvider>
    </QueryClientProvider>
  );
}
```

- [ ] **Step 2: Router with three routes**

```tsx
// frontend/src/app/router.tsx
import { createBrowserRouter } from "react-router";

import { AppLayout } from "./layout";
import { AuditPage } from "@/pages/audit-page";
import { HomePage } from "@/pages/home-page";
import { ReviewPage } from "@/pages/review-page";

export const router = createBrowserRouter([
  {
    element: <AppLayout />,
    children: [
      { index: true, element: <HomePage /> },
      { path: "review", element: <ReviewPage /> },
      { path: "audit", element: <AuditPage /> },
    ],
  },
]);
```

- [ ] **Step 3: main.tsx**

```tsx
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router";

import { Providers } from "./app/providers";
import { router } from "./app/router";
import "./index.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Providers>
      <RouterProvider router={router} />
    </Providers>
  </StrictMode>,
);
```

### Task 2: Layout, header, page stubs

**Files:**
- Create: `frontend/src/app/layout.tsx`, `frontend/src/components/backend-status.tsx`, `frontend/src/pages/home-page.tsx`, `frontend/src/pages/review-page.tsx`, `frontend/src/pages/audit-page.tsx`

**Interfaces:**
- Consumes: `useHealth()` from `@/api/hooks`.
- Produces: `AppLayout` (header + `<main>` + `<Outlet/>`), `BackendStatus` (shows `payment_mode`, `llm`, red when the query errors). Pages export `HomePage`, `ReviewPage`, `AuditPage` (filled by F04-F12).

- [ ] **Step 1: Layout**

```tsx
// frontend/src/app/layout.tsx
import { NavLink, Outlet } from "react-router";

import { BackendStatus } from "@/components/backend-status";
import { cn } from "@/lib/utils";

const links = [
  { to: "/", label: "აგენტი" },
  { to: "/review", label: "განხილვა" },
  { to: "/audit", label: "აუდიტი" },
];

export function AppLayout() {
  return (
    <div className="min-h-dvh bg-background text-foreground">
      <header className="sticky top-0 z-10 border-b bg-background/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center gap-4 px-4 py-3">
          <span className="font-semibold">DARAJI</span>
          <nav className="flex gap-1 text-sm">
            {links.map((l) => (
              <NavLink
                key={l.to}
                to={l.to}
                end
                className={({ isActive }) =>
                  cn("rounded-md px-2 py-1", isActive ? "bg-muted font-medium" : "text-muted-foreground")
                }
              >
                {l.label}
              </NavLink>
            ))}
          </nav>
          <BackendStatus className="ml-auto" />
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}
```

Labels render through `<Ka>` from F02.

- [ ] **Step 2: Backend status badge** (uses `Badge`; `variant="destructive"` when `isError`; text `payment_mode · llm`; tooltip with `tbc_base_url`).
- [ ] **Step 3: Page stubs** each return `<section aria-labelledby=...><h1 ...>…</h1></section>`.
- [ ] **Step 4: Verify**

Run: `cd frontend && npm run build && npm run lint && npm test`
Expected: all green. Then `npm run dev`, open `http://localhost:5173/`, `/review`, `/audit` at 375 px and 1280 px: header wraps without horizontal scroll; with backend stopped the status badge turns red.

- [ ] **Step 5: Commit**

```bash
git add frontend/src
git -c commit.gpgsign=false commit -m "Frontend: app shell with providers, routes and backend status"
```
