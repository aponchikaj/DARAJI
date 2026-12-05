// Which demo buttons can work right now (service.py demo_deliver / fast_forward rules).
import type { OrderView } from "@/api/schemas";

export function demoActions(order: OrderView | undefined) {
  const held = order?.state === "HELD" && !!order.merchant_order_id;
  const delivered = !!order?.delivered_at;
  return {
    deliver: held && !delivered,
    autoCapture: held && delivered, // 24 h after delivery without a complaint
    holdExpiry: held && !delivered, // 7 days without delivery
  };
}
