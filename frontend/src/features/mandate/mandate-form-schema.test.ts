import { describe, expect, it } from "vitest";

import {
  defaultMandateForm,
  makeMandateFormSchema,
  toTerms,
} from "./mandate-form-schema";

const today = new Date("2026-12-05T10:00:00Z");
const schema = makeMandateFormSchema(today);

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

  it("maps to MandateTermsInput in GEL", () =>
    expect(toTerms(defaultMandateForm(today))).toMatchObject({
      currency: "GEL",
      max_amount: 300,
    }));
});
