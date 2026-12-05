import { describe, expect, it } from "vitest";

import { hasGeorgian } from "./ka";

describe("hasGeorgian", () => {
  it.each([
    ["დარაჯი", true],
    ["189 ₾, ფასი", true],
    ["Sony WH-1000XM5", false],
  ])("%s -> %s", (text, expected) => expect(hasGeorgian(text)).toBe(expected));
});
