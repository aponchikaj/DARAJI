// Keeps schemas.ts in sync with backend contracts.py: reads the Python file and compares the enums.
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { ORDER_STATES, SettlementAction, Verdict } from "./schemas";

const py = readFileSync(
  path.resolve(__dirname, "../../../backend/src/daraji_backend/contracts.py"),
  "utf8",
);

function classBody(name: string): string {
  const m = py.match(
    new RegExp(`class ${name}\\b[^\\n]*\\n((?:[ \\t]+[^\\n]*\\n|\\n)+)`),
  );
  if (!m) throw new Error(`class ${name} not found in contracts.py`);
  return m[1];
}

function literals(src: string): string[] {
  return [...src.matchAll(/"([^"]+)"/g)].map((m) => m[1]);
}

describe("contracts.py sync", () => {
  it("OrderState", () => {
    const states = [...classBody("OrderState").matchAll(/^\s+(\w+)\s*=/gm)].map(
      (m) => m[1],
    );
    expect([...ORDER_STATES].sort()).toEqual(states.sort());
  });

  it("Verdict literals", () => {
    const body = classBody("Verdict");
    const field = (f: string) =>
      literals(body.match(new RegExp(`${f}: Literal\\[([^\\]]+)\\]`))![1]);
    expect(Verdict.shape.product_match.options).toEqual(field("product_match"));
    expect(Verdict.shape.damage.options).toEqual(field("damage"));
    expect(Verdict.shape.evidence_quality.options).toEqual(
      field("evidence_quality"),
    );
  });

  it("SettlementKind", () => {
    const m = py.match(/SettlementKind = Literal\[([\s\S]*?)\]/);
    expect(SettlementAction.shape.kind.options).toEqual(literals(m![1]));
  });

  it("Outcome", () => {
    const m = py.match(/Outcome = Literal\[([^\]]+)\]/);
    expect(literals(m![1])).toEqual(["ALLOW", "NEEDS_APPROVAL", "DENY"]);
  });
});
