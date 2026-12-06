import { describe, expect, it } from "vitest";

import {
  defaultMandateForm,
  makeMandateFormSchema,
  toTerms,
} from "./mandate-form-schema";
import { en } from "@/i18n/en";
import { ka } from "@/i18n/ka";

const today = new Date("2026-12-05T10:00:00Z");
const schema = makeMandateFormSchema(today, ka.validation);

describe("mandate form", () => {
  it("defaults to 300 GEL, headphones, a week ahead", () => {
    expect(defaultMandateForm(today)).toMatchObject({
      max_amount: 300,
      categories: ["headphones"],
      deadline: "2026-12-12",
      auto_approve_limit: 150,
    });
  });

  it("accepts the defaults", () =>
    expect(schema.safeParse(defaultMandateForm(today)).success).toBe(true));

  it("rejects auto_approve_limit above max_amount", () => {
    const r = schema.safeParse({
      ...defaultMandateForm(today),
      auto_approve_limit: 400,
    });
    expect(r.success).toBe(false);
    expect(r.error?.issues[0].path).toEqual(["auto_approve_limit"]);
  });

  it("uses the messages it is given", () => {
    const r = makeMandateFormSchema(today, en.validation).safeParse({
      ...defaultMandateForm(today),
      auto_approve_limit: 400,
    });
    expect(r.error?.issues[0].message).toBe(
      en.validation.autoApproveOverBudget,
    );
  });

  it("rejects a past deadline", () => {
    const r = schema.safeParse({
      ...defaultMandateForm(today),
      deadline: "2026-12-01",
    });
    expect(r.error?.issues[0].path).toEqual(["deadline"]);
  });

  it("rejects an empty category list", () =>
    expect(
      schema.safeParse({ ...defaultMandateForm(today), categories: [] })
        .success,
    ).toBe(false));

  it("accepts a 7000 GEL laptop mandate", () =>
    expect(
      schema.safeParse({
        ...defaultMandateForm(today),
        max_amount: 7000,
        categories: ["laptops"],
      }).success,
    ).toBe(true));

  it("accepts the 20000 GEL cap and rejects 25000 with the cap message", () => {
    const at = { ...defaultMandateForm(today), categories: ["laptops"] };
    expect(schema.safeParse({ ...at, max_amount: 20000 }).success).toBe(true);
    const r = schema.safeParse({ ...at, max_amount: 25000 });
    expect(r.success).toBe(false);
    expect(r.error?.issues[0].path).toEqual(["max_amount"]);
    expect(r.error?.issues[0].message).toBe(ka.validation.amountMax);
    expect(ka.validation.amountMax).toContain("20000");
    expect(en.validation.amountMax).toContain("20000");
  });

  it("rejects a malformed category id", () =>
    expect(
      schema.safeParse({
        ...defaultMandateForm(today),
        categories: ["Laptops!"],
      }).success,
    ).toBe(false));

  it("checks ids against an allowed list when one is given", () => {
    const strict = makeMandateFormSchema(today, ka.validation, [
      "headphones",
      "accessories",
    ]);
    const base = defaultMandateForm(today);
    expect(strict.safeParse(base).success).toBe(true);
    expect(strict.safeParse({ ...base, categories: ["laptops"] }).success).toBe(
      false,
    );
  });

  it("maps to MandateTermsInput in GEL", () =>
    expect(toTerms(defaultMandateForm(today))).toMatchObject({
      currency: "GEL",
      max_amount: 300,
    }));
});
