// Claimed vs real discount (real = against the 30-day median price, computed by the backend).
import type { CompareItem } from "@/api/schemas";

export type DiscountTone = "honest" | "inflated" | "none";

export function discountView(item: CompareItem): {
  claimed: string | null;
  real: string | null;
  gapPts: number | null;
  tone: DiscountTone;
} {
  const hasClaim = !!item.old_price && item.claimed_discount_pct > 0;
  const tone: DiscountTone =
    item.discount_honest === false
      ? "inflated"
      : item.discount_honest === true
        ? "honest"
        : "none";
  return {
    claimed: hasClaim ? `-${item.claimed_discount_pct}%` : null,
    real:
      item.real_discount_pct === null ? null : `-${item.real_discount_pct}%`,
    gapPts: hasClaim
      ? item.claimed_discount_pct - (item.real_discount_pct ?? 0)
      : null,
    tone,
  };
}
