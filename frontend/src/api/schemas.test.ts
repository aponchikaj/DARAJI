import { describe, expect, it } from "vitest";

import {
  auditFixture,
  bundleFixture,
  chatReplyFixture,
  comparisonFixture,
  mandateFixture,
  orderFixture,
  photosResultFixture,
  stepsFixture,
} from "./fixtures";
import {
  AuditPage,
  ChatReply,
  Comparison,
  EvidenceBundle,
  OpenMandate,
  OrderView,
  PhotosResult,
  StepsPage,
} from "./schemas";

describe("schemas accept backend-shaped responses", () => {
  it.each([
    ["OpenMandate", OpenMandate, mandateFixture],
    ["OrderView", OrderView, orderFixture],
    ["Comparison", Comparison, comparisonFixture],
    ["ChatReply", ChatReply, chatReplyFixture],
    ["StepsPage", StepsPage, stepsFixture],
    ["AuditPage", AuditPage, auditFixture],
    ["PhotosResult", PhotosResult, photosResultFixture],
    ["EvidenceBundle", EvidenceBundle, bundleFixture],
  ] as const)("%s", (_name, schema, fixture) => {
    expect(schema.safeParse(fixture).success).toBe(true);
  });
});

describe("OrderView", () => {
  it("rejects an unknown state", () => {
    expect(
      OrderView.safeParse({ ...orderFixture, state: "PAID" }).success,
    ).toBe(false);
  });

  it("drops fields the UI does not know (forward compatible)", () => {
    const parsed = OrderView.parse({ ...orderFixture, new_backend_field: 1 });
    expect(parsed).not.toHaveProperty("new_backend_field");
  });
});

describe("ChatReply", () => {
  it("keeps an unknown event type instead of failing the reply", () => {
    const r = ChatReply.parse({
      reply: "ok",
      events: [{ type: "something_new", x: 1 }],
    });
    expect(r.events[0]).toMatchObject({ type: "something_new", x: 1 });
  });

  it("accepts the busy reply (no mandate_id, no steps)", () => {
    const r = ChatReply.parse({
      reply: "დაკავებულია",
      events: [],
      error: true,
      busy: true,
    });
    expect(r.busy).toBe(true);
  });

  it("parses a decision event with its typed fields", () => {
    const r = ChatReply.parse(chatReplyFixture);
    const d = r.events.find((e) => e.type === "decision");
    expect(d).toMatchObject({
      order_id: "ORD-1001",
      outcome: "NEEDS_APPROVAL",
    });
  });
});
