import { describe, expect, it } from "vitest";

import {
  auditFixture,
  bundleFixture,
  chatReplyErrorFixture,
  chatReplyFixture,
  comparisonFixture,
  healthFixture,
  inspectionFixture,
  mandateFixture,
  orderFixture,
  photosResultFixture,
  productResearchFixture,
  stepsFixture,
} from "./fixtures";
import {
  AuditPage,
  ChatReply,
  Comparison,
  EvidenceBundle,
  Health,
  InspectionDetail,
  OpenMandate,
  OrderView,
  PhotosResult,
  ProductResearch,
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
    ["Health", Health, healthFixture],
    ["ChatReply (error)", ChatReply, chatReplyErrorFixture],
    ["InspectionDetail", InspectionDetail, inspectionFixture],
    ["ProductResearch", ProductResearch, productResearchFixture],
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

describe("AI endpoints (AI-73)", () => {
  it("health: llm_status parses, is null in mock mode, missing on older backends", () => {
    expect(Health.parse(healthFixture).llm_status?.primary).toBe("gemini");
    expect(
      Health.parse({ ...healthFixture, llm: "mock", llm_status: null })
        .llm_status,
    ).toBeNull();
    const { llm_status: _drop, ...old } = healthFixture;
    expect(Health.parse(old).llm_status).toBeUndefined();
  });

  it("chat error reply carries error_kind and retryable", () => {
    const r = ChatReply.parse(chatReplyErrorFixture);
    expect(r.error_kind).toBe("unavailable");
    expect(r.retryable).toBe(true);
    expect(
      ChatReply.safeParse({ ...chatReplyErrorFixture, error_kind: "boom" })
        .success,
    ).toBe(false);
  });

  it("busy reply is retryable without a kind", () => {
    const r = ChatReply.parse({
      reply: "დაკავებულია",
      events: [],
      error: true,
      busy: true,
      retryable: true,
    });
    expect(r.retryable).toBe(true);
    expect(r.error_kind).toBeUndefined();
  });

  it("inspection without a verdict parses", () => {
    const i = InspectionDetail.parse({
      ...inspectionFixture,
      verdict: null,
      samples: null,
      agreement: null,
      provider: null,
      model: null,
      prompt_sha: null,
      at: null,
    });
    expect(i.verdict).toBeNull();
    expect(i.degraded).toBe(false);
  });

  it("product research: verdict enum, empty lists default", () => {
    const {
      alternatives: _a,
      ineligible: _i,
      ...bare
    } = productResearchFixture;
    const r = ProductResearch.parse(bare);
    expect(r.alternatives).toEqual([]);
    expect(r.best?.local).toBe(true);
    expect(
      ProductResearch.safeParse({ ...productResearchFixture, verdict: "buy" })
        .success,
    ).toBe(false);
  });
});
