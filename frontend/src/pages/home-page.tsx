import { lazy, Suspense } from "react";

import { useCurrentOrder } from "@/api/hooks";
import { PageHeader } from "@/components/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { ApprovalDialog } from "@/features/approval/approval-dialog";
import { ChatPanel } from "@/features/chat/chat-panel";
import { ComparisonPanel } from "@/features/compare/comparison-panel";
import { DeliveryPanel } from "@/features/inspection/delivery-panel";
import { MandateCard } from "@/features/mandate/mandate-card";
import { OrderStatus } from "@/features/order/order-status";
import { useOrderFromUrl } from "@/features/order/use-order-from-url";
import { PolicyPanel } from "@/features/policy/policy-panel";
import { useT } from "@/i18n";
import { useUi } from "@/store/ui";

// react-hook-form + the resolver load only when there is no mandate yet
const MandateForm = lazy(() =>
  import("@/features/mandate/mandate-form").then((m) => ({
    default: m.MandateForm,
  })),
);

export function HomePage() {
  useOrderFromUrl();
  const t = useT();
  const mandateId = useUi((s) => s.currentMandateId);
  const setMandate = useUi((s) => s.setMandate);
  const order = useCurrentOrder().data;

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
            <MandateCard onNew={() => setMandate(null)} />
          ) : (
            <Suspense
              fallback={<Skeleton className="h-96 w-full rounded-xl" />}
            >
              <MandateForm />
            </Suspense>
          )}
          <ComparisonPanel />
        </div>
        <aside className="min-w-0 space-y-6">
          <ApprovalDialog key={`approval-${order?.order_id ?? "none"}`} />
          <OrderStatus />
          {order && (
            <DeliveryPanel key={`delivery-${order.order_id}`} order={order} />
          )}
          <PolicyPanel decision={order?.decision ?? null} />
        </aside>
      </div>
    </section>
  );
}
