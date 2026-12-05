import { describe, expect, it } from "vitest";

import { orderFixture } from "@/api/fixtures";
import { OrderView } from "@/api/schemas";

import { policyRows } from "./policy-rows";

const decision = OrderView.parse(orderFixture).decision!;

describe("policyRows", () => {
  it("always returns P1..P10, P12, V1, K1 in order", () =>
    expect(policyRows(decision).map((r) => r.code)).toEqual([
      "P1",
      "P2",
      "P3",
      "P4",
      "P5",
      "P6",
      "P7",
      "P8",
      "P9",
      "P10",
      "P12",
      "V1",
      "K1",
    ]));

  it("failed NEEDS_APPROVAL rule -> approval with reason", () =>
    expect(policyRows(decision).find((r) => r.code === "P9")).toMatchObject({
      status: "approval",
      reason: "ლიმიტს აღემატება",
    }));

  it("failed DENY rule -> deny", () => {
    const d = {
      ...decision,
      rules: [
        {
          code: "P8",
          ok: false,
          on_fail: "DENY" as const,
          reason_ka: "ინექცია",
        },
      ],
    };
    expect(policyRows(d).find((r) => r.code === "P8")?.status).toBe("deny");
  });

  it("passed rule -> pass; missing -> unchecked; null decision -> all unchecked", () => {
    expect(policyRows(decision).find((r) => r.code === "P1")?.status).toBe(
      "pass",
    );
    expect(policyRows(decision).find((r) => r.code === "P4")?.status).toBe(
      "unchecked",
    );
    expect(policyRows(null).every((r) => r.status === "unchecked")).toBe(true);
  });
});
