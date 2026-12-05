import { useHealth } from "@/api/hooks";
import { PageHeader } from "@/components/page-header";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { LoadingState } from "@/features/platform/query-state";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";
import { fill } from "@/lib/format";

export function StatusPage() {
  const t = useT();
  const s = t.platform.status;
  const health = useHealth();
  const h = health.data;
  const checked = health.dataUpdatedAt || health.errorUpdatedAt;
  const time = checked ? new Date(checked).toLocaleTimeString() : "";

  let body;
  if (!h && health.isPending) body = <LoadingState rows={2} />;
  else if (!h || health.isError) {
    body = (
      <Alert variant="destructive">
        <AlertTitle>
          <T>{s.down}</T>
        </AlertTitle>
        <AlertDescription>
          <Button
            size="sm"
            variant="outline"
            onClick={() => void health.refetch()}
          >
            <T>{t.platform.common.retry}</T>
          </Button>
        </AlertDescription>
      </Alert>
    );
  } else {
    const ok = h.ok && h.audit_chain_ok;
    body = (
      <div className="space-y-4">
        <Alert variant={ok ? "default" : "destructive"}>
          <AlertTitle>
            <T>{ok ? s.ok : s.degraded}</T>
          </AlertTitle>
        </Alert>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
          <dt>
            <T>{s.paymentMode}</T>
          </dt>
          <dd>{h.payment_mode}</dd>
          <dt>
            <T>{s.llm}</T>
          </dt>
          <dd>{h.llm}</dd>
          {h.llm_fallback && (
            <>
              <dt>
                <T>{s.llmFallback}</T>
              </dt>
              <dd>{h.llm_fallback}</dd>
            </>
          )}
          <dt>
            <T>{s.audit}</T>
          </dt>
          <dd>
            <T>
              {h.audit_chain_ok
                ? s.auditOk
                : fill(s.auditBroken, { seq: h.audit_broken_at ?? "?" })}
            </T>
          </dd>
          {h.payments_enabled !== undefined && (
            <>
              <dt>
                <T>{s.payments}</T>
              </dt>
              <dd>
                <T>{h.payments_enabled ? s.paymentsOn : s.paymentsOff}</T>
              </dd>
            </>
          )}
        </dl>
      </div>
    );
  }

  return (
    <section aria-labelledby="status-title" className="space-y-4">
      <PageHeader id="status-title" title={s.title} lead={s.lead} />
      {body}
      {time && (
        <T as="p" className="text-xs text-muted-foreground">
          {fill(s.checked, { time })}
        </T>
      )}
    </section>
  );
}
