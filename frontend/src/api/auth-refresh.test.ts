// Bearer token freshness: the request uses Supabase's current session, a 401 is retried once with a
// refreshed token, and a refused refresh ends as "signed out" (fetch and Supabase are mocked).
import type { Session, User } from "@supabase/supabase-js";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useAuth } from "@/features/auth/session";

import { dashboardFixture } from "./me.fixtures";

const auth = vi.hoisted(() => ({
  getSession: vi.fn(),
  refreshSession: vi.fn(),
}));
vi.mock("@/lib/supabase", () => ({
  supabase: { auth },
  supabaseStarted: () => true,
}));

const { meApi, authErrorKind } = await import("./me");

const session = (token: string) => ({
  data: { session: { access_token: token } as Session },
  error: null,
});
const ok = () =>
  new Response(JSON.stringify(dashboardFixture), { status: 200 });
const unauthorized = () =>
  new Response(JSON.stringify({ detail: "expired" }), { status: 401 });
const bearerOf = (spy: ReturnType<typeof vi.spyOn>, call: number) =>
  ((spy.mock.calls[call][1] as RequestInit).headers as Record<string, string>)
    .Authorization;

beforeEach(() => {
  useAuth.setState({
    status: "signedIn",
    session: { access_token: "stale" } as Session,
    user: { id: "u1" } as User,
  });
});
afterEach(() => {
  vi.restoreAllMocks();
  auth.getSession.mockReset();
  auth.refreshSession.mockReset();
  useAuth.setState({ status: "signedOut", session: null, user: null });
});

describe("Bearer token freshness", () => {
  it("sends the token Supabase holds now, not the one in the store (tab slept past expiry)", async () => {
    auth.getSession.mockResolvedValue(session("fresh"));
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(ok());
    await meApi.dashboard();
    expect(bearerOf(spy, 0)).toBe("Bearer fresh");
  });

  it("401 -> refresh once -> retry with the new token", async () => {
    auth.getSession.mockResolvedValue(session("old"));
    auth.refreshSession.mockResolvedValue(session("new"));
    const spy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(unauthorized())
      .mockResolvedValueOnce(ok());
    const d = await meApi.dashboard();
    expect(d.held_amount).toBe(189);
    expect(spy).toHaveBeenCalledTimes(2);
    expect(bearerOf(spy, 0)).toBe("Bearer old");
    expect(bearerOf(spy, 1)).toBe("Bearer new");
    expect(auth.refreshSession).toHaveBeenCalledTimes(1);
  });

  it("refresh refused (revoked session): one request, then signed out", async () => {
    auth.getSession.mockResolvedValue(session("old"));
    auth.refreshSession.mockResolvedValue({
      data: { session: null },
      error: new Error("revoked"),
    });
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(unauthorized());
    const err = await meApi.dashboard().catch((e: unknown) => e);
    expect(spy).toHaveBeenCalledTimes(1);
    expect(authErrorKind(err)).toBe("signedOut");
  });

  it("a second 401 with the refreshed token is final (no loop)", async () => {
    auth.getSession.mockResolvedValue(session("old"));
    auth.refreshSession.mockResolvedValue(session("new"));
    const spy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => unauthorized());
    const err = await meApi.dashboard().catch((e: unknown) => e);
    expect(spy).toHaveBeenCalledTimes(2);
    expect(authErrorKind(err)).toBe("signedOut");
  });

  it("other errors are not retried", async () => {
    auth.getSession.mockResolvedValue(session("old"));
    const spy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(
        new Response(JSON.stringify({ detail: "x" }), { status: 500 }),
      );
    await meApi.dashboard().catch(() => {});
    expect(spy).toHaveBeenCalledTimes(1);
    expect(auth.refreshSession).not.toHaveBeenCalled();
  });
});
