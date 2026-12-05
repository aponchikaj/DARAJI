import { describe, expect, it } from "vitest";

import { dictionaries } from "@/i18n";

import { internalLink, latestConsent, loginPath, matrixFrom } from "./helpers";
import {
  addressSchema,
  cardSchema,
  disputeSchema,
  looksLikeCardNumber,
  parseMoney,
  reviewSchema,
  ticketSchema,
  watchSchema,
} from "./schemas";

const t = dictionaries.en;
const now = new Date(2026, 11, 6); // 6 Dec 2026

describe("card form (masked metadata only)", () => {
  const schema = cardSchema(t, now);
  const ok = { brand: "Visa", last4: "4242", exp_month: "4", exp_year: "2029" };
  it("accepts brand, last4 and expiry", () =>
    expect(schema.safeParse(ok).success).toBe(true));
  it("refuses anything but exactly 4 digits", () => {
    expect(schema.safeParse({ ...ok, last4: "424" }).success).toBe(false);
    expect(schema.safeParse({ ...ok, last4: "4242424242424242" }).success).toBe(
      false,
    );
  });
  it("refuses a bad month and an expired card", () => {
    expect(schema.safeParse({ ...ok, exp_month: "13" }).success).toBe(false);
    expect(
      schema.safeParse({ ...ok, exp_month: "11", exp_year: "2026" }).success,
    ).toBe(false);
    expect(
      schema.safeParse({ ...ok, exp_month: "12", exp_year: "2026" }).success,
    ).toBe(true);
  });
  it("detects a 13-19 digit card number in free text", () => {
    expect(looksLikeCardNumber("my card 4242 4242 4242 4242")).toBe(true);
    expect(looksLikeCardNumber("order ORD-1001, 189 GEL")).toBe(false);
  });
});

describe("text limits mirror the backend", () => {
  it("dispute description <= 2000", () => {
    const s = disputeSchema(t);
    expect(
      s.safeParse({ reason: "damaged", description: "x".repeat(2000) }).success,
    ).toBe(true);
    expect(
      s.safeParse({ reason: "damaged", description: "x".repeat(2001) }).success,
    ).toBe(false);
    expect(s.safeParse({ reason: "damaged", description: "  " }).success).toBe(
      false,
    );
  });
  it("ticket body <= 4000, review comment <= 1000", () => {
    const tk = ticketSchema(t);
    const base = {
      subject: "s",
      category: "other" as const,
      body: "b",
      order_id: "",
    };
    expect(tk.safeParse(base).success).toBe(true);
    expect(tk.safeParse({ ...base, body: "x".repeat(4001) }).success).toBe(
      false,
    );
    expect(
      reviewSchema(t).safeParse({ rating: "5", comment: "x".repeat(1001) })
        .success,
    ).toBe(false);
  });
  it("watchlist target price is optional money", () => {
    const w = watchSchema(t);
    const base = { merchant_id: "merchant_a", product_id: "A-101" };
    expect(w.safeParse({ ...base, target_price: "" }).success).toBe(true);
    expect(w.safeParse({ ...base, target_price: "12,50" }).success).toBe(true);
    expect(w.safeParse({ ...base, target_price: "abc" }).success).toBe(false);
    expect(parseMoney("12,50")).toBe(12.5);
    expect(parseMoney(" ")).toBeNull();
  });
});

describe("helpers", () => {
  it("loginPath keeps where the user was", () =>
    expect(loginPath("/orders/ORD-1", "?x=1")).toBe(
      "/login?next=%2Forders%2FORD-1%3Fx%3D1",
    ));

  it("notification links stay in-app", () => {
    expect(internalLink({ order_id: "ORD-1", link: null })).toBe(
      "/orders/ORD-1",
    );
    expect(internalLink({ order_id: null, link: "/support/t1" })).toBe(
      "/support/t1",
    );
    expect(
      internalLink({ order_id: null, link: "https://evil.example" }),
    ).toBeNull();
    expect(internalLink({ order_id: null, link: "//evil.example" })).toBeNull();
  });

  it("settings matrix fills every kind x channel", () => {
    const m = matrixFrom([
      { kind: "price_alert", channel: "in_app", enabled: false },
    ]);
    expect(m).toHaveLength(14);
    expect(
      m.find((x) => x.kind === "price_alert" && x.channel === "in_app")
        ?.enabled,
    ).toBe(false);
    expect(
      m.find((x) => x.kind === "system" && x.channel === "in_app")?.enabled,
    ).toBe(true);
    expect(
      m.find((x) => x.kind === "system" && x.channel === "email")?.enabled,
    ).toBe(false);
  });
});

describe("address form mirrors backend AddressIn", () => {
  const s = addressSchema(t);
  const ok = {
    label: "",
    recipient: "Nino",
    phone: "+995 555 00 00 00",
    city: "Tbilisi",
    line1: "Rustaveli 1",
    line2: "",
    postal_code: "0108",
  };
  it("accepts a normal address with empty optionals", () => {
    expect(s.safeParse(ok).success).toBe(true);
    expect(s.safeParse({ ...ok, phone: "", postal_code: "" }).success).toBe(
      true,
    );
  });
  it("refuses a bad phone, postal code and over-long label", () => {
    expect(s.safeParse({ ...ok, phone: "call me" }).success).toBe(false);
    expect(s.safeParse({ ...ok, postal_code: "1" }).success).toBe(false);
    expect(s.safeParse({ ...ok, label: "x".repeat(61) }).success).toBe(false);
  });
});

describe("consents", () => {
  it("newest version of a kind wins; none = not granted", () => {
    const items = [
      {
        kind: "marketing" as const,
        version: "v1",
        granted: true,
        updated_at: "2026-12-01T00:00:00Z",
      },
      {
        kind: "marketing" as const,
        version: "v2",
        granted: false,
        updated_at: "2026-12-06T00:00:00Z",
      },
      {
        kind: "terms" as const,
        version: "v1",
        granted: true,
        updated_at: "2026-12-01T00:00:00Z",
      },
    ];
    expect(latestConsent(items, "marketing")).toBe(false);
    expect(latestConsent(items, "terms")).toBe(true);
    expect(latestConsent(items, "privacy")).toBe(false);
  });
});
