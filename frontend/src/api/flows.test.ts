// Regression tests for the frontend <-> backend flow audit (2026-12-06).
import { onlineManager, QueryClient } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { z } from "zod";

import { ApiError, request, retryAfterSeconds } from "./client";
import { healthFixture, orderFixture } from "./fixtures";
import {
  chatErrorRetryable,
  chatErrorTurn,
  chatKey,
  healthProbe,
  putOrder,
  qk,
} from "./hooks";
import { createQueryClient } from "./queryClient";
import { OrderView } from "./schemas";

afterEach(() => {
  vi.restoreAllMocks();
  onlineManager.setOnline(true);
});

describe("429 rate limit (chat)", () => {
  it("reads Retry-After into ApiError.retryAfter", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({ detail: "ძალიან ბევრი შეტყობინება; სცადე 7 წამში" }),
        {
          status: 429,
          headers: { "Retry-After": "7" },
        },
      ),
    );
    const err = await request("/chat", z.object({})).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(429);
    expect((err as ApiError).retryAfter).toBe(7);
    expect((err as ApiError).message).toContain("7 წამში");
  });

  it("parses only the delta-seconds form", () => {
    expect(retryAfterSeconds("12")).toBe(12);
    expect(retryAfterSeconds(null)).toBeUndefined();
    expect(retryAfterSeconds("")).toBeUndefined();
    expect(retryAfterSeconds("Wed, 21 Oct 2015 07:28:00 GMT")).toBeUndefined();
  });

  it("a rate-limited chat message offers retry; other 4xx do not", () => {
    expect(
      chatErrorRetryable(new ApiError("http", 429, "x", undefined, 5)),
    ).toBe(true);
    expect(chatErrorRetryable(new ApiError("network", 0, "x"))).toBe(true);
    expect(chatErrorRetryable(new ApiError("http", 502, "x"))).toBe(true);
    expect(chatErrorRetryable(new ApiError("http", 409, "x"))).toBe(false);
    expect(chatErrorRetryable(new ApiError("http", 422, "x"))).toBe(false);
    expect(chatErrorRetryable(new ApiError("schema", 200, "x"))).toBe(false);
  });
});

describe("backend down: polls pause instead of retrying forever", () => {
  it("a failed health probe takes the app offline, a good one brings it back", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(
      new TypeError("refused"),
    );
    await expect(healthProbe()).rejects.toBeInstanceOf(ApiError);
    expect(onlineManager.isOnline()).toBe(false);

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(healthFixture), { status: 200 }),
    );
    await healthProbe();
    expect(onlineManager.isOnline()).toBe(true);
  });

  it("while offline a poll does not hit the network; mutations still send", async () => {
    const qc = createQueryClient();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    onlineManager.setOnline(false);
    qc.fetchQuery({
      queryKey: ["orders"],
      queryFn: () => fetch("/api/orders"),
    }).catch(() => {});
    await new Promise((r) => setTimeout(r, 20));
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(qc.getQueryState(["orders"])?.fetchStatus).toBe("paused");
    expect(qc.getDefaultOptions().mutations?.networkMode).toBe("always");
    qc.clear();
  });
});

describe("putOrder (mutation result)", () => {
  it("drops the stale evidence check and invalidates every bundle version", async () => {
    const qc = new QueryClient();
    const order = OrderView.parse(orderFixture);
    const id = order.order_id;
    qc.setQueryData(qk.verify(id), { ok: true, checks: [] });
    qc.setQueryData(qk.bundle(id, "2026-12-06T00:00:00Z"), { stale: true });
    await putOrder(qc, order);
    expect(qc.getQueryData(qk.verify(id))).toBeUndefined();
    expect(
      qc.getQueryState(qk.bundle(id, "2026-12-06T00:00:00Z"))?.isInvalidated,
    ).toBe(true);
    expect(qc.getQueryData(qk.order(id))).toEqual(order);
  });

  it("a newer order version gets its own bundle key", () => {
    expect(qk.bundle("ORD-1", "a")).not.toEqual(qk.bundle("ORD-1", "b"));
    expect(qk.bundle("ORD-1")).toEqual(["bundle", "ORD-1"]);
  });
});

describe("chat busy is shared across components", () => {
  it("a running chat mutation of the session is visible under chatKey", async () => {
    const qc = new QueryClient();
    let finish!: () => void;
    const m = qc.getMutationCache().build(qc, {
      mutationKey: chatKey("web-1"),
      mutationFn: () => new Promise<void>((r) => (finish = r)),
    });
    const run = m.execute(undefined);
    expect(qc.isMutating({ mutationKey: chatKey("web-1") })).toBe(1);
    expect(qc.isMutating({ mutationKey: chatKey("web-2") })).toBe(0);
    await vi.waitFor(() => expect(finish).toBeTypeOf("function"));
    finish();
    await run;
    expect(qc.isMutating({ mutationKey: chatKey("web-1") })).toBe(0);
  });
});

describe("reload while the agent works", () => {
  it("the unload abort is not recorded as a failed reply (the server still answers)", () => {
    const aborted = new ApiError(
      "network",
      0,
      "სერვერთან კავშირი ვერ დამყარდა",
    );
    expect(chatErrorTurn(aborted, true)).toBeNull();
    expect(chatErrorTurn(aborted, false)).toMatchObject({
      error: true,
      retryable: true,
    });
    // a real HTTP failure while leaving is still recorded
    expect(chatErrorTurn(new ApiError("http", 500, "x"), true)).not.toBeNull();
  });
});
