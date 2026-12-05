// Orders that need a person (no queue endpoint: filtered from GET /api/orders).
import type { OrderView } from "@/api/schemas";

const newestFirst = (a: OrderView, b: OrderView) =>
  b.updated_at.localeCompare(a.updated_at);

export function reviewQueue(orders: OrderView[]) {
  const review = orders
    .filter((o) => o.state === "HUMAN_REVIEW")
    .sort(newestFirst);
  const flagged = orders
    .filter((o) => o.state !== "HUMAN_REVIEW" && o.warning)
    .sort(newestFirst);
  const approvals = orders
    .filter((o) => o.state === "APPROVAL_PENDING" && !o.warning)
    .sort(newestFirst);
  return {
    review,
    approvals,
    flagged,
    count: review.length + approvals.length + flagged.length,
  };
}
