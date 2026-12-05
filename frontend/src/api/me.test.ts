// Bearer auth, 401/403 handling and mutation invalidation for the platform API (fetch is mocked).
import type { Session, User } from "@supabase/supabase-js";
import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useAuth } from "@/features/auth/session";

import { registerTokenPrompt } from "./admin-token";
import { ApiError } from "./client";
import { adminApi, authErrorKind, meApi, publicApi } from "./me";
import {
  dashboardFixture,
  merchantsFixture,
  ordersPageFixture,
} from "./me.fixtures";
import { flatItems, invalidateAfter, meKeys, mutations } from "./me.hooks";

function respond(status: number, body: unknown) {
  return vi
    .spyOn(globalThis, "fetch")
    .mockResolvedValue(new Response(JSON.stringify(body), { status }));
}
const headersOf = (spy: ReturnType<typeof respond>, call = 0) =>
  (spy.mock.calls[call][1] as RequestInit).headers as Record<string, string>;

function signIn(token = "tok-123") {
  useAuth.setState({
    status: "signedIn",
    session: { access_token: token } as Session,
    user: { id: "u1" } as User,
  });
}

beforeEach(() => signIn());
afterEach(() => {
  vi.restoreAllMocks();
  useAuth.setState({ status: "signedOut", session: null, user: null });
});

describe("Bearer token", () => {
  it("sends Authorization: Bearer <access_token> on /api/me*", async () => {
    const spy = respond(200, dashboardFixture);
    const d = await meApi.dashboard();
    expect(d.held_amount).toBe(189);
    expect(spy.mock.calls[0][0]).toBe("/api/me/dashboard");
    expect(headersOf(spy).Authorization).toBe("Bearer tok-123");
  });

  it("sends cursor and limit, and the state filter", async () => {
    const spy = respond(200, ordersPageFixture);
    await meApi.orders({ cursor: "c2", state: "HELD" });
    expect(spy.mock.calls[0][0]).toBe(
      "/api/me/orders?cursor=c2&limit=20&state=HELD",
    );
  });

  it("uses Bearer (not the admin token) on /api/admin/* and never opens the token dialog", async () => {
    const prompt = vi.fn().mockResolvedValue("secret");
    const unregister = registerTokenPrompt(prompt);
    const spy = respond(401, { detail: "invalid token" });
    const err = await adminApi.users().catch((e: unknown) => e);
    unregister();
    expect(prompt).not.toHaveBeenCalled();
    expect(spy).toHaveBeenCalledTimes(1);
    expect(headersOf(spy).Authorization).toBe("Bearer tok-123");
    expect(headersOf(spy)["X-Admin-Token"]).toBeUndefined();
    expect(authErrorKind(err)).toBe("signedOut");
  });

  it("public routes send no token", async () => {
    const spy = respond(200, merchantsFixture);
    const list = await publicApi.merchants();
    expect(list.items[0].merchant_id).toBe("merchant_a");
    expect(headersOf(spy).Authorization).toBeUndefined();
  });
});

describe("401 / 403", () => {
  it("no session: 401 without a network call", async () => {
    useAuth.setState({ status: "signedOut", session: null, user: null });
    const spy = vi.spyOn(globalThis, "fetch");
    const err = await meApi.me().catch((e: unknown) => e);
    expect(spy).not.toHaveBeenCalled();
    expect(err).toBeInstanceOf(ApiError);
    expect(authErrorKind(err)).toBe("signedOut");
  });

  it("backend 401 -> signed out", async () => {
    respond(401, { detail: "expired" });
    expect(authErrorKind(await meApi.me().catch((e: unknown) => e))).toBe(
      "signedOut",
    );
  });

  it("backend 403 -> operator only", async () => {
    respond(403, { detail: "operator only" });
    expect(
      authErrorKind(await adminApi.tickets().catch((e: unknown) => e)),
    ).toBe("forbidden");
  });

  it("other errors are shown normally", () => {
    expect(authErrorKind(new ApiError("http", 409, "held"))).toBeNull();
    expect(authErrorKind(new ApiError("network", 0, "down"))).toBeNull();
    expect(authErrorKind(new Error("x"))).toBeNull();
  });
});

describe("mutation invalidation", () => {
  function spyQc() {
    const qc = new QueryClient();
    const spy = vi.spyOn(qc, "invalidateQueries").mockResolvedValue();
    const keys = () => spy.mock.calls.map((c) => c[0]?.queryKey);
    return { qc, keys };
  }

  it("opening a dispute refreshes my disputes and the dashboard", async () => {
    const { qc, keys } = spyQc();
    await invalidateAfter(qc, "u1", "openDispute", {
      order_id: "ORD-1",
      reason: "damaged",
      description: "x",
    });
    expect(keys()).toEqual([meKeys.disputes("u1"), meKeys.dashboard("u1")]);
  });

  it("a ticket reply refreshes that ticket and the list", async () => {
    const { qc, keys } = spyQc();
    await invalidateAfter(qc, "u1", "postTicketMessage", {
      id: "t1",
      body: "hi",
    });
    expect(keys()).toEqual([meKeys.ticket("u1", "t1"), meKeys.tickets("u1")]);
  });

  it("marking read refreshes every notification list (all + unread) and the counter", async () => {
    const qc = new QueryClient();
    qc.setQueryData(meKeys.notifications("u1", false), {
      pages: [],
      pageParams: [],
    });
    qc.setQueryData(meKeys.notifications("u1", true), {
      pages: [],
      pageParams: [],
    });
    qc.setQueryData(meKeys.dashboard("u1"), dashboardFixture);
    qc.setQueryData(meKeys.addresses("u1"), { items: [], next_cursor: null });
    await invalidateAfter(qc, "u1", "readNotification", "n1");
    const stale = (k: readonly unknown[]) => qc.getQueryState(k)?.isInvalidated;
    expect(stale(meKeys.notifications("u1", false))).toBe(true);
    expect(stale(meKeys.notifications("u1", true))).toBe(true);
    expect(stale(meKeys.dashboard("u1"))).toBe(true);
    expect(stale(meKeys.addresses("u1"))).toBe(false);
  });

  it("claiming the anonymous session refreshes everything I own, not another user's cache", async () => {
    const qc = new QueryClient();
    qc.setQueryData(meKeys.orders("u1"), { pages: [], pageParams: [] });
    qc.setQueryData(meKeys.orders("u2"), { pages: [], pageParams: [] });
    await invalidateAfter(qc, "u1", "claim", "web-1");
    expect(qc.getQueryState(meKeys.orders("u1"))?.isInvalidated).toBe(true);
    expect(qc.getQueryState(meKeys.orders("u2"))?.isInvalidated).toBe(false);
  });

  it("every mutation names at least one key, except the public contact form", () => {
    for (const [name, m] of Object.entries(mutations)) {
      const keys = (m.keys as (u: string, v: unknown) => unknown[])("u1", {
        id: "x",
      });
      if (name === "contact") expect(keys).toEqual([]);
      else expect(keys.length, name).toBeGreaterThan(0);
    }
  });

  it("card mutations send masked metadata only", async () => {
    const spy = respond(200, {
      id: "pm1",
      provider: "tbc",
      brand: "Visa",
      last4: "4242",
      exp_month: 4,
      exp_year: 2029,
      is_default: false,
      created_at: "2026-12-06",
    });
    await mutations.createPaymentMethod.fn({
      brand: "Visa",
      last4: "4242",
      exp_month: 4,
      exp_year: 2029,
    });
    const body = JSON.parse(
      (spy.mock.calls[0][1] as RequestInit).body as string,
    );
    expect(Object.keys(body).sort()).toEqual([
      "brand",
      "exp_month",
      "exp_year",
      "last4",
    ]);
  });
});

describe("flatItems", () => {
  it("joins cursor pages in order", () =>
    expect(
      flatItems([
        { items: [1, 2], next_cursor: "a" },
        { items: [3], next_cursor: null },
      ]),
    ).toEqual([1, 2, 3]));
  it("is empty before data", () => expect(flatItems(undefined)).toEqual([]));
});
