import { useOrder } from "@/api/hooks";
import { PageHeader } from "@/components/page-header";
import { ApprovalDialog } from "@/features/approval/approval-dialog";
import { ChatPanel } from "@/features/chat/chat-panel";
import { ComparisonPanel } from "@/features/compare/comparison-panel";
import { DeliveryPanel } from "@/features/inspection/delivery-panel";
import { MandateCard } from "@/features/mandate/mandate-card";
import { MandateForm } from "@/features/mandate/mandate-form";
import { OrderStatus, useOrderFromUrl } from "@/features/order/order-status";
import { PolicyPanel } from "@/features/policy/policy-panel";
import { useT } from "@/i18n";
import { useUi } from "@/store/ui";

export function HomePage() {
  useOrderFromUrl();
  const t = useT();
  const mandateId = useUi((s) => s.currentMandateId);
  const orderId = useUi((s) => s.currentOrderId);
  const setMandate = useUi((s) => s.setMandate);
  const order = useOrder(orderId).data;

  return (
    <section aria-labelledby="home-title">
      <PageHeader
        id="home-title"
        title={t.pages.agentTitle}
        lead={t.pages.agentLead}
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,24rem)]">
        <div className="min-w-0 space-y-6">
          <ChatPanel />
          {mandateId ? (
            <MandateCard mandateId={mandateId} onNew={() => setMandate(null)} />
          ) : (
            <MandateForm />
          )}
          <ComparisonPanel />
        </div>
        <aside className="min-w-0 space-y-6">
          <ApprovalDialog />
          <OrderStatus />
          {order && <DeliveryPanel order={order} />}
          <PolicyPanel decision={order?.decision ?? null} />
        </aside>
      </div>
    </section>
  );
}
