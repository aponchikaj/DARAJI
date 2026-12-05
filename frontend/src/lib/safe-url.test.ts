import { describe, expect, it } from "vitest";

import { safeHttpUrl } from "./safe-url";

describe("safeHttpUrl", () => {
  it.each([
    [
      "http://localhost:8200/checkout/emu1",
      "http://localhost:8200/checkout/emu1",
    ],
    [
      "https://ecom.tbcpayment.ge/pay?x=1",
      "https://ecom.tbcpayment.ge/pay?x=1",
    ],
  ])("keeps %s", (url, out) => expect(safeHttpUrl(url)).toBe(out));

  it.each([
    "javascript:alert(1)",
    " JaVaScRiPt:alert(1)",
    "data:text/html,<b>x</b>",
    "vbscript:x",
    "/relative",
    "",
    null,
    undefined,
  ])("rejects %s", (url) => expect(safeHttpUrl(url)).toBeNull());
});
