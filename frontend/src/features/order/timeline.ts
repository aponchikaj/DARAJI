// Order timeline from order.history (real transitions) plus the expected happy path.
import {
  TERMINAL_STATES,
  type OrderState,
  type OrderView,
} from "@/api/schemas";

export type StepStatus = "done" | "current" | "next" | "failed";
export type TimelineStep = {
  state: OrderState;
  status: StepStatus;
  at?: string;
  reason?: string;
};

const HAPPY_PATH: OrderState[] = [
  "PAYMENT_CREATED",
  "HELD",
  "INSPECTING",
  "CAPTURED",
];
const FAILED: ReadonlySet<OrderState> = new Set(["PAYMENT_FAILED", "DENIED"]);

export function timeline(order: OrderView): TimelineStep[] {
  const steps: TimelineStep[] = [];
  const first = order.history[0];
  steps.push({
    state: first ? first.from : order.state,
    status: "done",
    at: order.created_at,
  });
  for (const h of order.history)
    steps.push({ state: h.to, status: "done", at: h.at, reason: h.reason });

  const last = steps[steps.length - 1];
  if (FAILED.has(last.state)) last.status = "failed";
  else if (!TERMINAL_STATES.has(last.state)) {
    last.status = "current";
    const i = HAPPY_PATH.indexOf(last.state);
    const rest = i >= 0 ? HAPPY_PATH.slice(i + 1) : HAPPY_PATH;
    for (const state of rest) steps.push({ state, status: "next" });
  }
  return steps;
}

const round2 = (n: number) => Math.round(n * 100) / 100;

const MONEY_HELD: ReadonlySet<OrderState> = new Set([
  "HELD",
  "INSPECTING",
  "HUMAN_REVIEW",
]);

/** Held (authorized) amount, what the merchant got, what came back. null = no money held yet. */
export function moneyView(
  order: OrderView,
): { held: number; captured: number | null; returned: number | null } | null {
  const held = order.total;
  if (MONEY_HELD.has(order.state))
    return { held, captured: null, returned: null };
  if (order.state === "RELEASED") return { held, captured: 0, returned: held };
  if (order.state === "CAPTURED" || order.state === "PARTIAL_CAPTURED") {
    const captured = order.confirmed_amount ?? held;
    return { held, captured, returned: round2(held - captured) };
  }
  return null;
}
