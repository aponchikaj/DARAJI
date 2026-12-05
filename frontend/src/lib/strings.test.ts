import { describe, expect, it } from "vitest";

import { RULE_CODES } from "@/api/schemas";

import { hasGeorgian } from "./ka";
import { S } from "./strings";

describe("strings", () => {
  it("names every policy rule", () =>
    expect(Object.keys(S.rule)).toEqual([...RULE_CODES]));

  it("is Mkhedruli, no Mtavruli capitals", () => {
    const all = JSON.stringify(S);
    expect(hasGeorgian(all)).toBe(true);
    expect(/[Ა-Ჿ]/.test(all)).toBe(false);
  });
});
