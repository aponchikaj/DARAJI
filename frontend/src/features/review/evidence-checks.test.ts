import { describe, expect, it } from "vitest";

import { EvidenceVerification } from "@/api/schemas";

import { orderChecks } from "./evidence-checks";

const sample = {
  ok: false,
  checks: [
    {
      id: "open_mandate",
      label_ka: "ღია მანდატი",
      ok: true,
      detail_ka: "სწორია",
    },
    {
      id: "payment_amount",
      label_ka: "თანხა",
      ok: false,
      detail_ka: "მოსალოდნელი შეკვეთის ჯამი 99.00, ნაპოვნი მანდატში 129.00",
    },
    { id: "audit_chain", label_ka: "აუდიტი", ok: true, detail_ka: "" },
  ],
};

describe("evidence checks", () => {
  it("parses the verify payload", () => {
    expect(EvidenceVerification.parse(sample).checks).toHaveLength(3);
  });
  it("rejects a check without its Georgian detail", () => {
    const bad = { ok: true, checks: [{ id: "x", label_ka: "x", ok: true }] };
    expect(EvidenceVerification.safeParse(bad).success).toBe(false);
  });
  it("lists failures first and keeps the backend order otherwise", () => {
    const ids = orderChecks(EvidenceVerification.parse(sample).checks).map(
      (c) => c.id,
    );
    expect(ids).toEqual(["payment_amount", "open_mandate", "audit_chain"]);
  });
});
