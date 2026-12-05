// Policy rows: P1-P10, P12 (intent match), then V1 (spend velocity) and K1 (kill switch), always all in order (Decision.rules).
import { RULE_CODES, type Decision } from "@/api/schemas";

export type RowStatus = "pass" | "deny" | "approval" | "unchecked";
export type PolicyRow = {
  code: (typeof RULE_CODES)[number];
  status: RowStatus;
  reason: string;
};

export function policyRows(decision: Decision | null): PolicyRow[] {
  return RULE_CODES.map((code) => {
    const r = decision?.rules.find((x) => x.code === code);
    if (!r) return { code, status: "unchecked", reason: "" };
    const status: RowStatus = r.ok
      ? "pass"
      : r.on_fail === "DENY"
        ? "deny"
        : "approval";
    return { code, status, reason: r.reason_ka };
  });
}
