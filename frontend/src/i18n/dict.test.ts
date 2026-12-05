import { describe, expect, it } from "vitest";

import { ORDER_STATES, RULE_CODES } from "@/api/schemas";
import { hasGeorgian } from "@/lib/ka";

import { en } from "./en";
import { ka } from "./ka";

function keys(o: object, prefix = ""): string[] {
  return Object.entries(o).flatMap(([k, v]) =>
    v && typeof v === "object" ? keys(v, `${prefix}${k}.`) : [`${prefix}${k}`],
  );
}

describe("dictionaries", () => {
  it("en and ka have the same keys", () =>
    expect(keys(en).sort()).toEqual(keys(ka).sort()));

  it("name every policy rule and order state", () => {
    for (const d of [ka, en]) {
      expect(Object.keys(d.rule)).toEqual([...RULE_CODES]);
      expect(Object.keys(d.state).sort()).toEqual([...ORDER_STATES].sort());
    }
  });

  it("ka is Mkhedruli, no Mtavruli capitals", () => {
    const all = JSON.stringify(ka);
    expect(hasGeorgian(all)).toBe(true);
    expect(/[Ა-Ჿ]/.test(all)).toBe(false);
  });

  it("en has no Georgian except the switch back to Georgian", () => {
    const { lang: _lang, ...rest } = en;
    expect(hasGeorgian(JSON.stringify(rest))).toBe(false);
  });
});
