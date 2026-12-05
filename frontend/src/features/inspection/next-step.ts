// What the UI shows after the inspector's verdict (policy/settlement.py SettlementAction.kind).
import type { PhotosResult } from "@/api/schemas";

export type InspectionView =
  | { kind: "done" }
  | { kind: "offer"; amount: number; asks: string[] }
  | { kind: "more_evidence"; asks: string[] }
  | { kind: "human" };

export function nextStep(r: PhotosResult): InspectionView {
  switch (r.action.kind) {
    case "offer_discount":
      return {
        kind: "offer",
        amount: r.action.amount ?? r.order.pending_offer ?? 0,
        asks: [],
      };
    case "ask_more_evidence":
      return {
        kind: "more_evidence",
        asks: r.verdict?.missing_evidence_ka ?? [],
      };
    case "human_review":
      return { kind: "human" };
    default:
      return { kind: "done" };
  }
}
