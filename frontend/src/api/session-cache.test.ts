// Sign out / account switch clears the previous user's data; a Bearer 401 from a query or a mutation
// asks for /login; duplicate submits are dropped; opening a past chat claims the current one first.
import type { Session, User } from "@supabase/supabase-js";
import { MutationObserver, QueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useAuth } from "@/features/auth/session";
import { switchConversation } from "@/features/platform/helpers";
import { useUi } from "@/store/ui";

import { ApiError, authErrorKind } from "./client";
import { api } from "./endpoints";
import { chatReplyFixture, mandateFixture } from "./fixtures";
import { inFlightGuard, meKeys, mutations } from "./me.hooks";
import { createQueryClient } from "./queryClient";
import {
  clearUserCaches,
  onSignedOutError,
  signedOutTarget,
  watchUserChange,
} from "./session-cache";

const signIn = (id: string) =>
  useAuth.setState({
    status: "signedIn",
    session: { access_token: `t-${id}` } as Session,
    user: { id } as User,
  });
const signOut = () =>
  useAuth.setState({ status: "signedOut", session: null, user: null });
const bearer401 = () =>
  new ApiError("http", 401, "x", undefined, undefined, true);

afterEach(() => {
  vi.restoreAllMocks();
  signOut();
  useUi.getState().resetSession();
});

describe("user change", () => {
  it("clearUserCaches drops only that user's me/admin entries", () => {
    const qc = new QueryClient();
    qc.setQueryData(meKeys.dashboard("a"), 1);
    qc.setQueryData(meKeys.adminUsers("a"), 2);
    qc.setQueryData(meKeys.dashboard("b"), 3);
    qc.setQueryData(meKeys.merchants, 4);
    clearUserCaches(qc, "a");
    expect(qc.getQueryData(meKeys.dashboard("a"))).toBeUndefined();
    expect(qc.getQueryData(meKeys.adminUsers("a"))).toBeUndefined();
    expect(qc.getQueryData(meKeys.dashboard("b"))).toBe(3);
    expect(qc.getQueryData(meKeys.merchants)).toBe(4);
  });

  it("sign out forgets the user's lists and starts a new local chat", () => {
    const qc = new QueryClient();
    signIn("a");
    const off = watchUserChange(qc);
    qc.setQueryData(meKeys.orders("a"), { pages: [] });
    useUi.setState({
      turns: [{ id: "1", role: "user", text: "hi", steps: [], events: [] }],
      currentOrderId: "ORD-1",
    } as never);
    const before = useUi.getState().sessionId;
    signOut();
    off();
    expect(qc.getQueryData(meKeys.orders("a"))).toBeUndefined();
    expect(useUi.getState().turns).toEqual([]);
    expect(useUi.getState().currentOrderId).toBeNull();
    expect(useUi.getState().sessionId).not.toBe(before);
  });

  it("signing in (or a token refresh for the same user) keeps everything", () => {
    const qc = new QueryClient();
    const off = watchUserChange(qc);
    const sid = useUi.getState().sessionId;
    signIn("a");
    qc.setQueryData(meKeys.orders("a"), { pages: [] });
    signIn("a"); // TOKEN_REFRESHED: new session object, same user
    off();
    expect(qc.getQueryData(meKeys.orders("a"))).toBeDefined();
    expect(useUi.getState().sessionId).toBe(sid);
  });

  it("account switch on the same browser clears the first account", () => {
    const qc = new QueryClient();
    signIn("a");
    const off = watchUserChange(qc);
    qc.setQueryData(meKeys.profile("a"), { role: "operator" });
    signIn("b");
    off();
    expect(qc.getQueryData(meKeys.profile("a"))).toBeUndefined();
  });
});

describe("signed-out redirect", () => {
  it("fires for a failed mutation with a Bearer 401", async () => {
    const qc = createQueryClient();
    const spy = vi.fn();
    const off = onSignedOutError(qc, spy);
    const m = new MutationObserver(qc, {
      mutationFn: () => Promise.reject(bearer401()),
    });
    await m.mutate().catch(() => {});
    off();
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it("fires for a failed query with a Bearer 401", async () => {
    const qc = createQueryClient();
    const spy = vi.fn();
    const off = onSignedOutError(qc, spy);
    await qc
      .fetchQuery({
        queryKey: ["me", "u", "x"],
        queryFn: () => Promise.reject(bearer401()),
        retry: false,
      })
      .catch(() => {});
    off();
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it("ignores a 401 from an admin-token (demo) route, 403 and other errors", async () => {
    const qc = createQueryClient();
    const spy = vi.fn();
    const off = onSignedOutError(qc, spy);
    for (const e of [
      new ApiError("http", 401, "admin token"),
      new ApiError("http", 403, "x", undefined, undefined, true),
      new ApiError("http", 500, "x", undefined, undefined, true),
    ]) {
      const m = new MutationObserver(qc, {
        mutationFn: () => Promise.reject(e),
        meta: { silent: true },
      });
      await m.mutate().catch(() => {});
    }
    off();
    expect(spy).not.toHaveBeenCalled();
  });

  it("a Bearer 401 is not toasted (the redirect explains it); other mutation errors are", async () => {
    const qc = createQueryClient();
    const t = vi.spyOn(toast, "error").mockImplementation(() => "");
    for (const e of [bearer401(), new ApiError("http", 500, "boom")]) {
      const m = new MutationObserver(qc, {
        mutationFn: () => Promise.reject(e),
      });
      await m.mutate().catch(() => {});
    }
    expect(t).toHaveBeenCalledTimes(1);
    expect(t).toHaveBeenCalledWith("boom");
  });

  it("target keeps the page as next=, and stays put on auth pages", () => {
    expect(signedOutTarget("/orders", "?state=HELD")).toBe(
      "/login?next=%2Forders%3Fstate%3DHELD",
    );
    expect(signedOutTarget("/login", "?next=%2F")).toBeNull();
    expect(signedOutTarget("/reset-password")).toBeNull();
    expect(signedOutTarget("/loginx")).not.toBeNull();
  });
});

describe("double submit", () => {
  it("drops a second call with the same variables while the first runs", () => {
    const g = inFlightGuard();
    expect(g.begin({ subject: "a" })).toBe(true);
    expect(g.begin({ subject: "a" })).toBe(false);
    expect(g.begin({ subject: "b" })).toBe(true); // other row / other values
    g.end({ subject: "a" });
    expect(g.begin({ subject: "a" })).toBe(true);
    expect(g.begin(undefined)).toBe(true);
    expect(g.begin(undefined)).toBe(false);
  });
});

describe("setRole invalidation", () => {
  it("changing my own role refreshes my profile (the operator gate)", () => {
    expect(
      mutations.setRole.keys("me", { userId: "me", role: "user" }),
    ).toContainEqual(meKeys.profile("me"));
    expect(
      mutations.setRole.keys("me", { userId: "other", role: "user" }),
    ).not.toContainEqual(meKeys.profile("me"));
  });
});

describe("switchConversation", () => {
  const withChat = () =>
    useUi.setState({
      sessionId: "web-current",
      turns: [{ id: "1", role: "user", text: "hi", steps: [], events: [] }],
    } as never);

  it("claims the chat on screen, then opens the other one", async () => {
    withChat();
    const claim = vi.fn().mockResolvedValue({ chats: 1 });
    expect(await switchConversation("web-old", claim)).toBe(true);
    expect(claim).toHaveBeenCalledWith("web-current");
    expect(useUi.getState().sessionId).toBe("web-old");
    expect(useUi.getState().turns).toEqual([]);
  });

  it("a failed claim keeps the current chat", async () => {
    withChat();
    const claim = vi.fn().mockRejectedValue(new Error("down"));
    expect(await switchConversation("web-old", claim)).toBe(false);
    expect(useUi.getState().sessionId).toBe("web-current");
    expect(useUi.getState().turns).toHaveLength(1);
  });

  it("no claim for an empty chat or the same chat", async () => {
    const claim = vi.fn();
    useUi.setState({ sessionId: "web-empty", turns: [] });
    await switchConversation("web-old", claim);
    withChat();
    await switchConversation("web-current", claim);
    expect(claim).not.toHaveBeenCalled();
  });
});

describe("anonymous-capable routes carry the token when signed in", () => {
  const authOf = (spy: ReturnType<typeof vi.spyOn>) =>
    ((spy.mock.calls[0][1] as RequestInit).headers as Record<string, string>)
      .Authorization;
  const reply = (body: unknown, status = 200) =>
    vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(JSON.stringify(body), { status }));

  it("POST /api/chat links the chat to the signed-in user", async () => {
    signIn("a");
    const spy = reply(chatReplyFixture);
    await api.chat("hi", "web-1");
    expect(authOf(spy)).toBe("Bearer t-a");
  });

  it("POST /api/mandates too", async () => {
    signIn("a");
    const spy = reply(mandateFixture);
    await api.createMandate({
      category: "electronics",
      max_amount: 100,
    } as never);
    expect(authOf(spy)).toBe("Bearer t-a");
  });

  it("anonymous: no Authorization header", async () => {
    const spy = reply(chatReplyFixture);
    await api.chat("hi", "web-1");
    expect(authOf(spy)).toBeUndefined();
  });

  it("an error there is never 'signed out' (the backend treats a bad token as anonymous)", async () => {
    signIn("a");
    reply({ detail: "x" }, 401);
    const err = await api.chat("hi", "web-1").catch((e: unknown) => e);
    expect(authErrorKind(err)).toBeNull();
  });
});
