import { toast } from "sonner";

import {
  useDashboard,
  useIsOperator,
  useMe,
  useMeMutation,
} from "@/api/me.hooks";
import { ORDER_STATES } from "@/api/schemas";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useFmt } from "@/features/platform/format";
import { appLinks, operatorLinks } from "@/features/platform/nav";
import {
  EmptyState,
  LinkList,
  QueryState,
} from "@/features/platform/query-state";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";
import { fill } from "@/lib/format";
import { useUi } from "@/store/ui";

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <T>{label}</T>
        </CardTitle>
      </CardHeader>
      <CardContent className="text-2xl font-semibold">{value}</CardContent>
    </Card>
  );
}

function ClaimCard() {
  const t = useT();
  const d = t.platform.dashboard;
  const sessionId = useUi((s) => s.sessionId);
  const claim = useMeMutation("claim");
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <T as="h2">{d.claimTitle}</T>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <T as="p" className="text-sm text-muted-foreground">
          {d.claimLead}
        </T>
        <Button
          variant="outline"
          disabled={claim.isPending}
          onClick={() =>
            claim.mutate(sessionId, {
              onSuccess: (r) => toast.success(fill(d.claimed, r)),
            })
          }
        >
          <T>{d.claim}</T>
        </Button>
      </CardContent>
    </Card>
  );
}

export function DashboardPage() {
  const t = useT();
  const d = t.platform.dashboard;
  const fmt = useFmt();
  const me = useMe();
  const dashboard = useDashboard();
  const operator = useIsOperator();
  const name = me.data?.full_name;

  return (
    <section aria-labelledby="dashboard-title" className="space-y-6">
      <PageHeader
        id="dashboard-title"
        title={name ? fill(d.hello, { name }) : d.title}
        lead={d.lead}
      />
      <QueryState query={dashboard} rows={4}>
        {(s) => {
          const byState = ORDER_STATES.filter(
            (st) => (s.orders_by_state[st] ?? 0) > 0,
          );
          return (
            <div className="space-y-6">
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <Stat label={d.held} value={fmt.gel(s.held_amount)} />
                <Stat label={d.spent} value={fmt.gel(s.spent_this_month)} />
                <Stat label={d.active} value={String(s.active_orders)} />
                <Stat label={d.unread} value={String(s.unread_notifications)} />
                <Stat label={d.openDisputes} value={String(s.open_disputes)} />
                <Stat label={d.openTickets} value={String(s.open_tickets)} />
              </div>
              <section className="space-y-2">
                <T as="h2" className="text-lg font-semibold">
                  {d.byState}
                </T>
                {byState.length === 0 ? (
                  <EmptyState text={d.noOrders} />
                ) : (
                  <ul className="space-y-1 text-sm">
                    {byState.map((st) => (
                      <li key={st}>
                        <T>{t.state[st]}</T>: {s.orders_by_state[st]}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          );
        }}
      </QueryState>
      <ClaimCard />
      <section className="space-y-2">
        <T as="h2" className="text-lg font-semibold">
          {d.quickLinks}
        </T>
        <LinkList links={appLinks(t)} />
        {operator && <LinkList links={operatorLinks(t)} />}
      </section>
    </section>
  );
}
