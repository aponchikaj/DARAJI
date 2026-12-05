import { describe, expect, it } from "vitest";

import { comparisonFixture } from "@/api/fixtures";
import { Comparison } from "@/api/schemas";

import { discountView } from "./discount";

const [liar, honest] = Comparison.parse(comparisonFixture).items;

describe("discountView", () => {
  it("flags an inflated claim with the gap", () =>
    expect(discountView(liar)).toEqual({
      claimed: "-43%",
      real: "-5%",
      gapPts: 38,
      tone: "inflated",
    }));
  it("honest claim", () => expect(discountView(honest).tone).toBe("honest"));
  it("no claim", () =>
    expect(
      discountView({
        ...honest,
        old_price: null,
        claimed_discount_pct: 0,
        discount_honest: null,
      }),
    ).toEqual({ claimed: null, real: "-22%", gapPts: null, tone: "none" }));
});
