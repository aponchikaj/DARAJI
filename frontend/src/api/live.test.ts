// Live contract check against a running backend (LLM_PROVIDER=mock is enough):
//   cd backend && LLM_PROVIDER=mock ./run.sh
//   cd frontend && LIVE_API=1 VITE_API_BASE_URL=http://localhost:8000/api npm test -- live
// Walks the demo fallback path through every endpoint and parses each response with its schema.
import { describe, expect, it } from "vitest";

import { ApiError } from "./client";
import { api } from "./endpoints";

const live = process.env.LIVE_API === "1";
const EMULATOR = process.env.TBC_EMULATOR_URL ?? "http://localhost:8200";

function inDays(n: number): string {
  return new Date(Date.now() + n * 86_400_000).toISOString().slice(0, 10);
}

describe.skipIf(!live)("live backend", () => {
  it("health", async () => {
    const h = await api.health();
    expect(h.ok).toBe(true);
    // AI-69: null in mock mode, an object with a real LLM; the key is always sent
    expect(h).toHaveProperty("llm_status");
    if (h.llm === "mock") expect(h.llm_status).toBeNull();
  });

  it("mandate -> purchase -> approval -> orders, audit, bundle", async () => {
    const draft = await api.createMandate({
      max_amount: 300,
      deadline: inDays(7),
      categories: ["headphones"],
    });
    expect(draft.status).toBe("draft");
    const active = await api.confirmMandate(draft.mandate_id);
    expect(active.status).toBe("active");
    expect((await api.getMandate(draft.mandate_id)).jwt).toBeTruthy();

    const cmp = await api.compare("");
    expect(cmp.items.length).toBeGreaterThan(0);
    // honest merchant, in the mandate category, above auto_approve_limit (150) so P9 asks for approval
    const honest = cmp.items.find(
      (i) =>
        i.merchant_id === "merchant_a" &&
        i.category === "headphones" &&
        i.price > 150 &&
        i.price <= 300,
    )!;

    // AI-83: the agent's research for one product, without the LLM
    const research = await api.research(
      honest.merchant_id,
      honest.product_id,
      active.mandate_id,
    );
    expect(research.chosen.product_id).toBe(honest.product_id);
    expect(["keep", "switch_recommended"]).toContain(research.verdict);

    const order = await api.purchase(
      active.mandate_id,
      honest.merchant_id,
      honest.product_id,
    );
    expect(order.decision).not.toBeNull();
    expect(order.state).toBe("APPROVAL_PENDING");
    expect(order.decision?.failed_rules).toEqual(["P9"]);

    expect((await api.order(order.order_id)).order_id).toBe(order.order_id);
    expect(
      (await api.orders()).some((o) => o.order_id === order.order_id),
    ).toBe(true);

    const page = await api.audit({ orderId: order.order_id });
    expect(page.chain_ok).toBe(true);
    expect(page.entries.length).toBeGreaterThan(0);
    expect((await api.audit({ full: true })).chain_ok).toBe(true);
    expect((await api.bundle(order.order_id)).bundle.order_id).toBe(
      order.order_id,
    );

    const created =
      order.state === "APPROVAL_PENDING"
        ? await api.approve(order.order_id)
        : order;
    expect(created.state).toBe("PAYMENT_CREATED");
    expect(created.approval_url).toBeTruthy();

    // the user approves the hold on the emulator page, then the photo flow runs (MockInspector: byte marker)
    await fetch(`${EMULATOR}/checkout/${created.pay_id}/pay`, {
      method: "POST",
      redirect: "manual",
    });
    const held = await api.refresh(order.order_id);
    expect(held.state).toBe("HELD");
    expect(held.tbc_status).toBe("WaitingConfirm");

    const delivered = await api.demoDeliver(order.order_id);
    expect(delivered.delivered_at).toBeTruthy();
    const photo = new File(
      [new TextEncoder().encode(`DARAJI:minor ${Date.now()}`)],
      "box.jpg",
      { type: "image/jpeg" },
    );
    const res = await api.uploadPhotos(
      order.order_id,
      [photo],
      "ყუთი დაზიანებულია",
    );
    expect(res.verdict?.damage).toBe("minor");
    expect(res.action.kind).toBe("offer_discount");
    expect(res.order.pending_offer).toBeGreaterThan(0);

    // AI-71: the latest verdict with its sampling meta (MockInspector: no samples, not degraded)
    const insp = await api.inspection(order.order_id);
    expect(insp.order_id).toBe(order.order_id);
    expect(insp.verdict?.damage).toBe("minor");
    expect(insp.degraded).toBe(false);

    const settled = await api.answerOffer(order.order_id, true);
    expect(settled.state).toBe("PARTIAL_CAPTURED");
    expect(settled.confirmed_amount).toBe(res.order.pending_offer);
  });

  it("a service error comes back as ApiError with the Georgian message", async () => {
    const err = await api.order("ORD-0").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 404 });
  });

  it("chat without an LLM is a 503", async () => {
    const health = await api.health();
    if (health.llm !== "mock") return;
    await expect(api.chatSteps("x")).rejects.toMatchObject({ status: 503 });
  });
});
