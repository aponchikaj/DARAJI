import { describe, expect, it } from "vitest";

import { ChatReply } from "@/api/schemas";

const offer = (over: Record<string, unknown>) => ({
  merchant_id: "merchant_a",
  merchant_name: "მაღაზია A",
  product_id: "A-105",
  name: "უსადენო ყურსასმენი X200",
  price: 185,
  effective_price: 175.75,
  cashback_amount: 9.25,
  local: true,
  city: "თბილისი",
  match: "same",
  discount_honest: true,
  real_discount_pct: 5,
  delivery_by: "2026-12-06",
  eligible: true,
  trust_notes_ka: [],
  ...over,
});

describe("product_research chat event", () => {
  it("parses the research result the agent emits", () => {
    const reply = ChatReply.parse({
      reply: "მაღაზია A-ში იგივე X200 იაფია",
      events: [
        {
          type: "product_research",
          verdict: "switch_recommended",
          chosen: offer({
            merchant_id: "merchant_b",
            product_id: "B-104",
            local: false,
            match: "chosen",
          }),
          best: offer({}),
          alternatives: [],
          reasons_ka: ["იგივე მოდელია"],
        },
      ],
    });
    const e = reply.events[0] as { verdict: string; best: { local: boolean } };
    expect(e.verdict).toBe("switch_recommended");
    expect(e.best.local).toBe(true);
  });
});
