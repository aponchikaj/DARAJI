import { describe, expect, it } from "vitest";

import { orderFixture } from "@/api/fixtures";
import { OrderView } from "@/api/schemas";

import { moneyView, timeline } from "./timeline";

const held = OrderView.parse(orderFixture);
const pairs = (o: OrderView) => timeline(o).map((s) => [s.state, s.status]);

describe("timeline", () => {
  it("history is done, current state is current, happy path follows", () =>
    expect(pairs(held)).toEqual([
      ["CHECKOUT_READY", "done"],
      ["APPROVAL_PENDING", "done"],
      ["PAYMENT_CREATED", "done"],
      ["HELD", "current"],
      ["INSPECTING", "next"],
      ["CAPTURED", "next"],
    ]));

  it("no history: current state then the happy path", () =>
    expect(pairs({ ...held, state: "PAYMENT_CREATED", history: [] })).toEqual([
      ["PAYMENT_CREATED", "current"],
      ["HELD", "next"],
      ["INSPECTING", "next"],
      ["CAPTURED", "next"],
    ]));

  it("PAYMENT_FAILED is a failed end", () => {
    const failed: OrderView = {
      ...held,
      state: "PAYMENT_FAILED",
      history: [
        ...held.history.slice(0, 2),
        {
          from: "PAYMENT_CREATED",
          to: "PAYMENT_FAILED",
          at: "x",
          reason: "Failed",
        },
      ],
    };
    expect(timeline(failed).at(-1)).toMatchObject({
      state: "PAYMENT_FAILED",
      status: "failed",
    });
  });

  it("terminal states are done with nothing after", () => {
    const done: OrderView = {
      ...held,
      state: "RELEASED",
      history: [
        ...held.history,
        { from: "HELD", to: "RELEASED", at: "y", reason: "7d" },
      ],
    };
    expect(timeline(done).at(-1)).toMatchObject({
      state: "RELEASED",
      status: "done",
    });
    expect(timeline(done).some((s) => s.status === "next")).toBe(false);
  });
});

describe("moneyView", () => {
  it.each([
    "CHECKOUT_READY",
    "APPROVAL_PENDING",
    "PAYMENT_CREATED",
    "PAYMENT_FAILED",
    "DENIED",
  ] as const)("%s: no money held yet -> null", (state) =>
    expect(moneyView({ ...held, state })).toBeNull(),
  );
  it("held only", () =>
    expect(moneyView(held)).toEqual({
      held: 189,
      captured: null,
      returned: null,
    }));
  it("partial capture returns the difference", () =>
    expect(
      moneyView({
        ...held,
        state: "PARTIAL_CAPTURED",
        confirmed_amount: 160.65,
      }),
    ).toEqual({
      held: 189,
      captured: 160.65,
      returned: 28.35,
    }));
  it("release returns everything", () =>
    expect(moneyView({ ...held, state: "RELEASED" })).toEqual({
      held: 189,
      captured: 0,
      returned: 189,
    }));
});
