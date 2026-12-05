import { describe, expect, it } from "vitest";

import { formatDay, formatGel, shortSig } from "./format";

const plain = (s: string) => s.replace(/ /g, " ");

describe("format", () => {
  it.each([
    [189.5, "189,50 ₾"],
    [300, "300,00 ₾"],
    [1189.5, "1 189,50 ₾"],
    [-28.35, "-28,35 ₾"],
  ])("GEL %s", (n, s) => expect(plain(formatGel(n))).toBe(s));
  it("GEL in English", () =>
    expect(plain(formatGel(1189.5, "en"))).toBe("1,189.50 ₾"));
  it("day in English", () =>
    expect(formatDay("2026-12-12", "en")).toBe("12 December 2026"));
  it("day from a date", () =>
    expect(formatDay("2026-12-12")).toBe("12 დეკემბერი, 2026"));
  it("bad input passes through", () => expect(formatDay("soon")).toBe("soon"));
  it("short signature", () =>
    expect(shortSig("h.p.abcdefghijklmnop")).toBe("efghijklmnop"));
});
