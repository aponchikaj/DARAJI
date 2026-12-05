// Order polling: how often /api/orders/{id} is read per state, measured with real QueryObservers and fake
// timers (4 observers of one order, as on the agent page, mounted at different times).
import { QueryObserver } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "./endpoints";
import { orderFixture } from "./fixtures";
import { POLL_ORDER_MS, POLL_ORDER_WAITING_MS, orderPollMs, qk } from "./hooks";
import { createQueryClient } from "./queryClient";
import { OrderView, type OrderState } from "./schemas";

// TanStack schedules refetchInterval only when `window` exists (it is not "the server"): set before imports
vi.hoisted(() => {
  const g = globalThis as { window?: unknown };
  g.window ??= { addEventListener() {}, removeEventListener() {} };
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("orderPollMs", () => {
  it("polls fast before the first answer and while the machine works", () => {
    expect(orderPollMs(undefined)).toBe(POLL_ORDER_MS);
    for (const s of [
      "PAYMENT_CREATED",
      "INSPECTING",
      "CHECKOUT_READY",
    ] as const)
      expect(orderPollMs(s)).toBe(POLL_ORDER_MS);
  });
  it("polls slower while waiting on a person", () => {
    for (const s of ["APPROVAL_PENDING", "HELD", "HUMAN_REVIEW"] as const)
      expect(orderPollMs(s)).toBe(POLL_ORDER_WAITING_MS);
  });
  it("stops once settled", () => {
    for (const s of [
      "CAPTURED",
      "RELEASED",
      "DENIED",
      "PAYMENT_FAILED",
    ] as const)
      expect(orderPollMs(s)).toBe(false);
  });
});

/** Requests in 60 s for an order sitting in `state`, read by 4 observers mounted 400 ms apart. */
async function requestsPerMinute(state: OrderState): Promise<number> {
  vi.useFakeTimers();
  const order = { ...OrderView.parse(orderFixture), state };
  const spy = vi
    .spyOn(api, "order")
    .mockImplementation(
      () => new Promise((r) => setTimeout(() => r(order), 80)),
    );
  const qc = createQueryClient(); // the app's defaults (staleTime 1 s)
  const opts = {
    queryKey: qk.order("ORD-1"),
    queryFn: () => api.order("ORD-1"),
    // the same option useOrder passes
    refetchInterval: (q: { state: { data?: { state: OrderState } } }) =>
      orderPollMs(q.state.data?.state),
  };
  const offs: (() => void)[] = [];
  for (let i = 0; i < 4; i++) {
    if (i) await vi.advanceTimersByTimeAsync(400);
    offs.push(new QueryObserver(qc, opts as never).subscribe(() => {}));
  }
  await vi.advanceTimersByTimeAsync(60_000);
  offs.forEach((off) => off());
  qc.clear();
  if (process.env.MEASURE)
    console.log(`[measure] ${state}: ${spy.mock.calls.length} req/min`);
  return spy.mock.calls.length;
}

describe("order requests per minute (4 observers share one poll)", () => {
  it("INSPECTING: one request every 2 s, not one per observer", async () => {
    const n = await requestsPerMinute("INSPECTING");
    expect(n).toBeGreaterThanOrEqual(28);
    expect(n).toBeLessThanOrEqual(33);
  });
  it("HELD: one request every 5 s (was every 2 s: ~32/min)", async () => {
    const n = await requestsPerMinute("HELD");
    expect(n).toBeLessThanOrEqual(14);
  });
  it("CAPTURED: no polling (only a mount refetch once the data is over 1 s old)", async () => {
    expect(await requestsPerMinute("CAPTURED")).toBeLessThanOrEqual(2);
  });
});
