// Parse tests for the Wave 4 routes (AI-24/25/35/70/72, audit head).
import { describe, expect, it } from "vitest";

import {
  AuditHead,
  ChatCost,
  ChatEvent,
  LlmUsage,
  ProductDetail,
  PromoDetail,
} from "./schemas";

describe("wave 4 schemas", () => {
  it("parses the audit head with and without a checkpoint", () => {
    const h = AuditHead.parse({
      seq: 42,
      hash: "ab".repeat(32),
      checkpoint: {
        seq: 40,
        head_hash: "cd".repeat(32),
        signed_at: "2026-12-06T10:00:00+00:00",
        signature: "eyJ...",
      },
      anchors_ok: true,
      problem: null,
    });
    expect(h.checkpoint?.seq).toBe(40);
    expect(
      AuditHead.parse({
        seq: 0,
        hash: "0".repeat(64),
        checkpoint: null,
        anchors_ok: false,
        problem: "history rewritten: hash differs at 3",
      }).anchors_ok,
    ).toBe(false);
  });

  it("parses the new chat events", () => {
    expect(
      ChatEvent.parse({ type: "kb_sources", ids: ["hold-1"] }),
    ).toMatchObject({
      ids: ["hold-1"],
    });
    expect(
      ChatEvent.parse({
        type: "preference_saved",
        key: "delivery_city",
        value: "ბათუმი",
      }),
    ).toMatchObject({ key: "delivery_city" });
    expect(
      ChatEvent.parse({ type: "plan", candidates: ["A/A-101", "B/B-201"] }),
    ).toMatchObject({ candidates: ["A/A-101", "B/B-201"] });
  });

  it("parses LLM usage and chat cost (AI-70)", () => {
    const u = LlmUsage.parse({
      since: "2026-12-05T10:00:00+00:00",
      hours: 24,
      by: [
        {
          provider: "gemini",
          model: "gemini-2.5-flash",
          purpose: null,
          calls: 10,
          ok_calls: 9,
          tokens_in: 12000,
          tokens_out: 800,
          cost_usd: 0.0123,
          fallback_calls: 1,
          p95_latency_ms: 2300,
        },
      ],
      totals: {
        calls: 10,
        ok_calls: 9,
        tokens_in: 12000,
        tokens_out: 800,
        fallback_calls: 1,
        cost_usd: 0.0123,
      },
    });
    expect(u.by[0].purpose).toBeNull();
    expect(
      ChatCost.parse({
        session_id: "web-1",
        calls: 3,
        tokens_in: 100,
        tokens_out: 20,
        cost_usd: 0.0004,
      }).calls,
    ).toBe(3);
  });

  it("parses product and promo detail, clean and quarantined (AI-72)", () => {
    const clean = ProductDetail.parse({
      merchant_id: "A",
      id: "A-101",
      name: "ყურსასმენი S1",
      category: "headphones",
      price: 129,
      old_price: 159,
      in_stock: true,
      delivery_days: 2,
      promo_id: "A-CASHBACK",
      color: "შავი",
      model: "S1",
      description: "კარგი ხმა",
    });
    expect(clean.description).toBe("კარგი ხმა");
    const dirty = ProductDetail.parse({
      merchant_id: "B",
      id: "B-201",
      name: "[დაბლოკილი ტექსტი]",
      category: null,
      price: 99,
      old_price: 199,
      in_stock: true,
      delivery_days: 1,
      quarantined: true,
      description_quarantined: true,
    });
    expect(dirty.description).toBeUndefined();
    expect(dirty.description_quarantined).toBe(true);
    const promo = PromoDetail.parse({
      merchant_id: "B",
      promo_id: "B-PROMO",
      cashback_percent: 10,
      min_amount: 100,
      eligible_cards: ["TBC"],
      excluded_categories: [],
      valid_until: "2026-12-31",
      text_quarantined: true,
    });
    expect(promo.text).toBeUndefined();
    expect(promo.text_quarantined).toBe(true);
  });
});
