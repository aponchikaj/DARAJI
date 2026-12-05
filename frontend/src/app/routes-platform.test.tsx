// Route table: every plan page resolves to a lazy component; guarded pages render nothing
// (a <Navigate> to /login) when signed out and the page itself when signed in.
import type { Session, User } from "@supabase/supabase-js";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ComponentType } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter, matchRoutes } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { meFixture } from "@/api/me.fixtures";
import { meKeys } from "@/api/me.hooks";
import { Me } from "@/api/me.schemas";
import { useAuth } from "@/features/auth/session";

import { PLATFORM_PAGES, platformRoutes, type Guard } from "./routes-platform";

/** production-plan.md section 1, "New pages". */
const PLAN: Record<string, Guard> = {
  dashboard: "auth",
  orders: "auth",
  "orders/:id": "auth",
  mandates: "auth",
  conversations: "auth",
  watchlist: "auth",
  notifications: "auth",
  disputes: "auth",
  "disputes/:id": "auth",
  support: "auth",
  "support/new": "auth",
  "support/:id": "auth",
  "account/addresses": "auth",
  "account/payment-methods": "auth",
  "account/notifications": "auth",
  "account/privacy": "auth",
  merchants: null,
  "merchants/:id": null,
  pricing: null,
  "buyer-protection": null,
  help: null,
  contact: null,
  about: null,
  status: null,
  "admin/users": "operator",
  "admin/disputes": "operator",
  "admin/tickets": "operator",
  // functional stand-ins until the design session ships its own auth/account pages (then remove both sides)
  login: null,
  signup: null,
  "forgot-password": null,
  "reset-password": null,
  account: "auth",
  "account/settings": "auth",
};

/** Pages owned by the design session: never defined here. */
const DESIGN_OWNED = [
  "",
  "how-it-works",
  "ai",
  "rules",
  "test",
  "terms",
  "privacy",
  "review",
  "audit",
];

const sample = (path: string) => `/${path.replace(":id", "X-1")}`;

async function component(path: string): Promise<ComponentType> {
  const route = platformRoutes.find((r) => r.path === path)!;
  const lazy = route.lazy as () => Promise<{ Component: ComponentType }>;
  return (await lazy()).Component;
}

/** `backendRole`: the role GET /api/me returned for u1 (seeded in the cache; renderToString runs no fetch). */
function render(path: string, Page: ComponentType, backendRole?: string) {
  const qc = new QueryClient();
  if (backendRole)
    qc.setQueryData(
      meKeys.profile("u1"),
      Me.parse({ ...meFixture, user_id: "u1", role: backendRole }),
    );
  return renderToString(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[sample(path)]}>
        <Page />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

type AuthState = ReturnType<typeof useAuth.getState>;
/** renderToString reads zustand's server snapshot (the store's initial state object): set both. */
const initial = { ...useAuth.getInitialState() };
function setAuth(state: Partial<AuthState>) {
  useAuth.setState(state);
  Object.assign(useAuth.getInitialState(), state);
}
const signedOut = () =>
  setAuth({ status: "signedOut", session: null, user: null });
const signedIn = (role = "user") =>
  setAuth({
    status: "signedIn",
    session: { access_token: "t" } as Session,
    user: { id: "u1", user_metadata: { role } } as unknown as User,
  });

afterEach(() => {
  Object.assign(useAuth.getInitialState(), initial);
  useAuth.setState(initial);
});

describe("platform routes", () => {
  it("cover exactly the plan's new pages with the right guard", () => {
    expect(
      Object.fromEntries(PLATFORM_PAGES.map((p) => [p.path, p.guard])),
    ).toEqual(PLAN);
    for (const r of platformRoutes)
      expect((r.handle as { guard: Guard }).guard).toBe(PLAN[r.path!]);
  });

  it("never define a design-session page", () => {
    for (const p of PLATFORM_PAGES) expect(DESIGN_OWNED).not.toContain(p.path);
  });

  it.each(Object.keys(PLAN))("/%s matches its own route", (path) => {
    const m = matchRoutes(platformRoutes, sample(path));
    expect(m?.[m.length - 1].route.path).toBe(path);
  });

  it("support/new is not swallowed by support/:id", () => {
    const m = matchRoutes(platformRoutes, "/support/new");
    expect(m?.[0].route.path).toBe("support/new");
  });

  it.each(Object.keys(PLAN))("/%s lazy-loads a component", async (path) => {
    expect(typeof (await component(path))).toBe("function");
  });

  const guardedPaths = Object.entries(PLAN)
    .filter(([, g]) => g)
    .map(([p]) => p);

  it.each(guardedPaths)(
    "/%s redirects (renders nothing) when signed out",
    async (path) => {
      signedOut();
      expect(render(path, await component(path))).toBe("");
    },
  );

  it.each(
    Object.entries(PLAN)
      .filter(([, g]) => g === "auth")
      .map(([p]) => p),
  )("/%s renders the page when signed in", async (path) => {
    signedIn();
    expect(render(path, await component(path))).toContain("<h1");
  });

  it("an operator page renders for an operator (role from GET /api/me)", async () => {
    signedIn("user");
    expect(
      render("admin/users", await component("admin/users"), "operator"),
    ).toContain("admin-users-title");
  });

  it("an operator page shows the operator-only notice to a signed-in user", async () => {
    signedIn("user");
    const html = render("admin/users", await component("admin/users"), "user");
    expect(html).not.toContain("admin-users-title");
    expect(html).toContain("<h1");
  });

  it("user_metadata.role = operator (user-editable) does not open the operator UI", async () => {
    signedIn("operator");
    const html = render("admin/users", await component("admin/users"), "user");
    expect(html).not.toContain("admin-users-title");
    expect(html).toContain("<h1");
  });

  it("waits for the backend profile before deciding (no flash of the console)", async () => {
    signedIn("operator");
    const html = render("admin/users", await component("admin/users"));
    expect(html).not.toContain("admin-users-title");
  });

  it.each(
    Object.entries(PLAN)
      .filter(([, g]) => !g)
      .map(([p]) => p),
  )("/%s is public", async (path) => {
    signedOut();
    expect(render(path, await component(path))).toContain("<h1");
  });
});
