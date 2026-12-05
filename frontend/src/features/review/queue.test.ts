import { describe, expect, it } from "vitest";

import { orderFixture } from "@/api/fixtures";
import { OrderView } from "@/api/schemas";

import { reviewQueue } from "./queue";

const o = (
  id: string,
  state: OrderView["state"],
  extra: Partial<OrderView> = {},
): OrderView => ({
  ...OrderView.parse(orderFixture),
  order_id: id,
  state,
  ...extra,
});

describe("reviewQueue", () => {
  it("groups orders by what a person must do", () => {
    const q = reviewQueue([
      o("1", "HUMAN_REVIEW"),
      o("2", "APPROVAL_PENDING"),
      o("3", "HELD", { warning: "TBC 502" }),
      o("4", "CAPTURED"),
    ]);
    expect(
      [q.review, q.approvals, q.flagged].map((g) => g.map((x) => x.order_id)),
    ).toEqual([["1"], ["2"], ["3"]]);
    expect(q.count).toBe(3);
  });

  it("review wins over flagged", () => {
    const q = reviewQueue([o("1", "HUMAN_REVIEW", { warning: "x" })]);
    expect(q.review).toHaveLength(1);
    expect(q.flagged).toHaveLength(0);
  });

  it("newest first", () => {
    const q = reviewQueue([
      o("old", "HUMAN_REVIEW", { updated_at: "2026-12-05T10:00:00Z" }),
      o("new", "HUMAN_REVIEW", { updated_at: "2026-12-05T11:00:00Z" }),
    ]);
    expect(q.review.map((x) => x.order_id)).toEqual(["new", "old"]);
  });
});
