import { describe, expect, it } from "vitest";

import { orderFixture } from "@/api/fixtures";
import { OrderView } from "@/api/schemas";

import { demoActions } from "./availability";

const held = OrderView.parse(orderFixture);

describe("demoActions", () => {
  it("HELD, not delivered: deliver + 7d release, no auto capture", () =>
    expect(demoActions(held)).toEqual({
      deliver: true,
      autoCapture: false,
      holdExpiry: true,
    }));

  it("HELD, delivered: auto capture only", () =>
    expect(
      demoActions({ ...held, delivered_at: "2026-12-05T11:00:00Z" }),
    ).toEqual({
      deliver: false,
      autoCapture: true,
      holdExpiry: false,
    }));

  it("nothing outside HELD or without an order", () => {
    expect(
      Object.values(demoActions({ ...held, state: "CAPTURED" })).some(Boolean),
    ).toBe(false);
    expect(Object.values(demoActions(undefined)).some(Boolean)).toBe(false);
  });
});
