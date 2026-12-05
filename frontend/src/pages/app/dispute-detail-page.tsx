import { Link, useParams } from "react-router";
import { toast } from "sonner";

import { useDispute, useMeMutation } from "@/api/me.hooks";
import { Ka } from "@/components/ka";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useFmt } from "@/features/platform/format";
import { QueryState } from "@/features/platform/query-state";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

export function DisputeDetailPage() {
  const t = useT();
  const d = t.platform.disputes;
  const fmt = useFmt();
  const { id = "" } = useParams();
  const dispute = useDispute(id);
  const cancel = useMeMutation("cancelDispute");
  return (
    <section aria-labelledby="dispute-title" className="space-y-4">
      <PageHeader id="dispute-title" title={d.detailTitle} lead={d.lead} />
      <Button asChild variant="link" className="px-0">
        <Link to="/disputes">
          <T>{t.platform.common.back}</T>
        </Link>
      </Button>
      <QueryState query={dispute}>
        {(x) => (
          <div className="space-y-4">
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
              <dt>
                <T>{d.order}</T>
              </dt>
              <dd>
                <Link
                  to={`/orders/${encodeURIComponent(x.order_id)}`}
                  className="underline"
                >
                  {x.order_id}
                </Link>
              </dd>
              <dt>
                <T>{d.reasonLabel}</T>
              </dt>
              <dd>
                <T>{d.reason[x.reason]}</T>
              </dd>
              <dt>
                <T>{d.statusLabel}</T>
              </dt>
              <dd>
                <Badge variant="secondary">
                  <T>{d.status[x.status]}</T>
                </Badge>
              </dd>
              <dt>
                <T>{d.created}</T>
              </dt>
              <dd>{fmt.day(x.created_at)}</dd>
              {x.resolved_at && (
                <>
                  <dt>
                    <T>{d.resolvedAt}</T>
                  </dt>
                  <dd>{fmt.day(x.resolved_at)}</dd>
                </>
              )}
            </dl>
            <p className="text-sm whitespace-pre-wrap">{x.description}</p>
            {x.resolution_note && (
              <div className="space-y-1">
                <T as="h2" className="font-semibold">
                  {d.resolution}
                </T>
                <Ka as="p" className="text-sm">
                  {x.resolution_note}
                </Ka>
              </div>
            )}
            {(x.status === "open" || x.status === "under_review") && (
              <Button
                variant="outline"
                disabled={cancel.isPending}
                onClick={() =>
                  cancel.mutate(x.id, {
                    onSuccess: () => toast.success(d.cancelled),
                  })
                }
              >
                <T>{d.cancel}</T>
              </Button>
            )}
          </div>
        )}
      </QueryState>
    </section>
  );
}
