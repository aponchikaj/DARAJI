import {
  CheckCircle2,
  Circle,
  CircleDot,
  ExternalLink,
  Loader2,
  Lock,
  XCircle,
} from "lucide-react";
import { useEffect } from "react";
import { useSearchParams } from "react-router";

import { useCurrentOrder, useRefreshPayment } from "@/api/hooks";
import type { OrderView } from "@/api/schemas";
import { Ka } from "@/components/ka";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { T, useLocale, useT } from "@/i18n";
import { formatGel } from "@/lib/format";
import { safeHttpUrl } from "@/lib/safe-url";
import { cn } from "@/lib/utils";
import { useUi } from "@/store/ui";

import { moneyView, timeline, type StepStatus } from "./timeline";

/** After the TBC page the backend redirects to /?order=<id>: select that order. */
export function useOrderFromUrl() {
  const [params, setParams] = useSearchParams();
  const setOrder = useUi((s) => s.setOrder);
  const id = params.get("order");
  useEffect(() => {
    if (!id) return;
    setOrder(id);
    setParams({}, { replace: true });
  }, [id, setOrder, setParams]);
}

const STEP: Record<StepStatus, { Icon: typeof Circle; tone: string }> = {
  done: { Icon: CheckCircle2, tone: "text-success" },
  current: { Icon: CircleDot, tone: "text-foreground" },
  next: { Icon: Circle, tone: "text-muted-foreground/60" },
  failed: { Icon: XCircle, tone: "text-destructive" },
};

function Timeline({ order }: { order: OrderView }) {
  const t = useT();
  return (
    <ol aria-label={t.order.timeline} className="space-y-2">
      {timeline(order).map((s, i) => {
        const { Icon, tone } = STEP[s.status];
        return (
          <li
            key={`${s.state}-${i}`}
            className="flex items-center gap-2 text-sm"
            aria-current={s.status === "current" ? "step" : undefined}
          >
            <Icon className={cn("size-4 shrink-0", tone)} aria-hidden />
            <T
              className={cn(
                s.status === "next" && "text-muted-foreground",
                s.status === "current" && "font-medium",
              )}
            >
              {t.state[s.state]}
            </T>
          </li>
        );
      })}
    </ol>
  );
}

function Money({ order }: { order: OrderView }) {
  const t = useT();
  const locale = useLocale();
  const m = moneyView(order);
  if (!m) return null;
  const cells = [
    { label: t.order.amountHeld, value: m.held },
    { label: t.order.amountCaptured, value: m.captured },
    { label: t.order.amountReturned, value: m.returned },
  ].filter((c) => c.value !== null);
  return (
    <dl className="grid grid-cols-3 gap-2 rounded-lg bg-muted/50 p-3">
      {cells.map((c) => (
        <div key={c.label}>
          <dt className="text-xs text-muted-foreground">
            <T>{c.label}</T>
          </dt>
          <dd className="font-medium tabular-nums">
            {formatGel(c.value!, locale)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** Current order: where it is, where the money is, and the TBC step. */
export function OrderStatus() {
  const t = useT();
  const orderId = useUi((s) => s.currentOrderId);
  const setOrder = useUi((s) => s.setOrder);
  const order = useCurrentOrder();
  const refresh = useRefreshPayment();

  if (!orderId) return null;
  if (order.isPending) return <Skeleton className="h-72 w-full rounded-xl" />;
  if (order.isError) {
    return (
      <Alert variant="destructive">
        <AlertDescription className="flex flex-wrap items-center gap-2">
          <Ka>{order.error.message}</Ka>
          <Button size="sm" variant="outline" onClick={() => setOrder(null)}>
            <T>{t.order.dismiss}</T>
          </Button>
        </AlertDescription>
      </Alert>
    );
  }

  const o = order.data;
  const payUrl = safeHttpUrl(o.approval_url);
  const item = o.checkout.items[0];
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-baseline gap-2">
          <T as="h2">{t.order.title}</T>
          <span className="font-mono text-xs text-muted-foreground">
            {o.order_id}
          </span>
        </CardTitle>
        <CardAction>
          <Badge variant="secondary">
            <T>{t.state[o.state]}</T>
          </Badge>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-4">
        {item && (
          <p className="text-sm">
            <span className="font-medium">{item.name}</span>
            <span className="text-muted-foreground"> · {o.merchant_id}</span>
          </p>
        )}

        <Money order={o} />

        {o.state === "PAYMENT_CREATED" && payUrl && (
          <div className="space-y-2">
            <div className="flex flex-wrap gap-2">
              <Button asChild>
                <a href={payUrl} target="_blank" rel="noopener noreferrer">
                  <T>{t.order.payOnTbc}</T>
                  <ExternalLink aria-hidden />
                </a>
              </Button>
              <Button
                variant="outline"
                onClick={() => refresh.mutate(o.order_id)}
                disabled={refresh.isPending}
              >
                {refresh.isPending && (
                  <Loader2 className="animate-spin" aria-hidden />
                )}
                <T>{t.order.iConfirmed}</T>
              </Button>
            </div>
            <T as="p" className="text-xs text-muted-foreground">
              {t.order.payHint}
            </T>
          </div>
        )}

        {(o.state === "HELD" || o.state === "INSPECTING") && (
          <Alert>
            <Lock aria-hidden />
            <AlertTitle>
              <T>{t.order.held}</T>
            </AlertTitle>
            <AlertDescription>
              <T>{t.order.heldHint}</T>
            </AlertDescription>
          </Alert>
        )}

        {o.state === "PAYMENT_FAILED" && (
          <Alert variant="destructive">
            <XCircle aria-hidden />
            <AlertTitle>
              <T>{t.order.declined}</T>
            </AlertTitle>
            {o.result_code && (
              <AlertDescription>
                <T>{t.resultCode[o.result_code] ?? o.result_code}</T>
              </AlertDescription>
            )}
          </Alert>
        )}

        {o.warning && (
          <Alert variant="destructive">
            <AlertTitle>
              <T>{t.order.flagged}</T>
            </AlertTitle>
            <AlertDescription>
              <Ka>{o.warning}</Ka>
            </AlertDescription>
          </Alert>
        )}

        <Timeline order={o} />

        {o.tbc_status && (
          <p className="text-xs text-muted-foreground">
            <T>{t.order.tbcStatus}</T>:{" "}
            <span className="font-mono">{o.tbc_status}</span>
          </p>
        )}
      </CardContent>
    </Card>
  );
}
