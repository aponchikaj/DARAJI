import { Loader2, ShieldCheck, ShieldX } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import {
  useApprove,
  useBundle,
  useDeny,
  useHumanDecision,
  useOrders,
  useRefreshPayment,
} from "@/api/hooks";
import type { HumanAction, OrderView } from "@/api/schemas";
import { Ka } from "@/components/ka";
import { PageHeader } from "@/components/page-header";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { actorKind } from "@/features/audit/audit-row";
import {
  FraudSignals,
  VerdictCard,
} from "@/features/inspection/delivery-panel";
import { PolicyPanel } from "@/features/policy/policy-panel";
import { EvidenceVerify } from "@/features/review/evidence-verify";
import { KillSwitch } from "@/features/review/kill-switch";
import { reviewQueue } from "@/features/review/queue";
import { useLocale, useT } from "@/i18n";
import { T } from "@/i18n/t";
import { formatGel } from "@/lib/format";
import { cn } from "@/lib/utils";

type Group = "review" | "approvals" | "flagged";

function OrderList({
  orders,
  selected,
  onSelect,
}: {
  orders: OrderView[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const t = useT();
  const locale = useLocale();
  if (!orders.length) {
    return (
      <T as="p" className="py-6 text-center text-sm text-muted-foreground">
        {t.review.empty}
      </T>
    );
  }
  return (
    <ul className="divide-y">
      {orders.map((o) => (
        <li key={o.order_id}>
          <button
            type="button"
            onClick={() => onSelect(o.order_id)}
            aria-current={selected === o.order_id}
            className={cn(
              "w-full rounded-md px-2 py-2 text-left hover:bg-muted/60 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
              selected === o.order_id && "bg-muted",
            )}
          >
            <div className="flex items-baseline justify-between gap-2">
              <span className="font-mono text-xs">{o.order_id}</span>
              <span className="text-sm font-medium tabular-nums">
                {formatGel(o.total, locale)}
              </span>
            </div>
            <p className="truncate text-sm">{o.checkout.items[0]?.name}</p>
            {o.fraud_signals.length > 0 && (
              <p className="text-xs text-destructive">
                {o.fraud_signals.length} ⚑
              </p>
            )}
          </button>
        </li>
      ))}
    </ul>
  );
}

/** What the confirm dialog will send: fixed when the dialog opens, so a re-sorted queue cannot change it. */
type PendingDecision = { orderId: string; action: HumanAction; amount: number };

function DecisionButtons({ order }: { order: OrderView }) {
  const t = useT();
  const locale = useLocale();
  const decide = useHumanDecision({ silent: true });
  const [pending, setPending] = useState<PendingDecision | null>(null);
  const [amount, setAmount] = useState(
    () => order.pending_offer ?? Math.round(order.total * 85) / 100,
  );
  const amountOk =
    Number.isFinite(amount) && amount > 0 && amount < order.total;

  const label: Record<HumanAction, string> = {
    capture_full: t.review.captureFull,
    capture_partial: t.review.capturePartial,
    release: t.review.release,
  };
  const open = (action: HumanAction) =>
    setPending({
      orderId: order.order_id,
      action,
      amount:
        action === "capture_partial"
          ? amount
          : action === "capture_full"
            ? order.total
            : 0,
    });
  // the order may have left HUMAN_REVIEW (another tab, a timer) while the dialog was open
  const stillOpen =
    pending?.orderId === order.order_id && order.state === "HUMAN_REVIEW";

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <Button onClick={() => open("capture_full")}>
          <T>{t.review.captureFull}</T>
        </Button>
        <Button variant="outline" onClick={() => open("release")}>
          <T>{t.review.release}</T>
        </Button>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <div className="space-y-1">
          <Label htmlFor="partial">
            <T>{t.review.amount}</T>
          </Label>
          <Input
            id="partial"
            type="number"
            inputMode="decimal"
            className="w-32"
            value={Number.isFinite(amount) ? amount : ""}
            min={0.01}
            max={order.total}
            step="0.01"
            aria-invalid={!amountOk}
            onChange={(e) => setAmount(e.target.valueAsNumber)}
          />
        </div>
        <Button
          variant="secondary"
          disabled={!amountOk}
          onClick={() => open("capture_partial")}
        >
          <T>{t.review.capturePartial}</T>
        </Button>
      </div>
      <T as="p" className="text-xs text-muted-foreground">
        {t.review.actorNote}
      </T>

      <Dialog
        open={pending !== null}
        onOpenChange={(o) => !o && !decide.isPending && setPending(null)}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              <T>{t.review.confirmTitle}</T>
            </DialogTitle>
            <DialogDescription>
              {pending && <T>{label[pending.action]}</T>}: {pending?.orderId} ·{" "}
              {pending && formatGel(pending.amount, locale)}
            </DialogDescription>
          </DialogHeader>
          {decide.error && (
            <Alert variant="destructive">
              <AlertDescription>
                <Ka>{decide.error.message}</Ka>
              </AlertDescription>
            </Alert>
          )}
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setPending(null)}
              disabled={decide.isPending}
            >
              <T>{t.review.cancel}</T>
            </Button>
            <Button
              disabled={decide.isPending || !stillOpen}
              onClick={() =>
                pending &&
                decide.mutate(
                  {
                    orderId: pending.orderId,
                    action: pending.action,
                    amount:
                      pending.action === "capture_partial"
                        ? pending.amount
                        : undefined,
                  },
                  { onSuccess: () => setPending(null) },
                )
              }
            >
              {decide.isPending && (
                <Loader2 className="animate-spin" aria-hidden />
              )}
              <T>{t.review.confirm}</T>
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function ApprovalButtons({ order }: { order: OrderView }) {
  const t = useT();
  const approve = useApprove();
  const deny = useDeny();
  const busy = approve.isPending || deny.isPending;
  return (
    <div className="flex flex-wrap gap-2">
      <Button onClick={() => approve.mutate(order.order_id)} disabled={busy}>
        <T>{t.approval.approve}</T>
      </Button>
      <Button
        variant="outline"
        onClick={() => deny.mutate(order.order_id)}
        disabled={busy}
      >
        <T>{t.approval.reject}</T>
      </Button>
    </div>
  );
}

function Detail({ order, group }: { order: OrderView; group: Group }) {
  const t = useT();
  const locale = useLocale();
  const bundle = useBundle(order.order_id, order.updated_at);
  const recheck = useRefreshPayment();
  const b = bundle.data;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-baseline gap-2">
          <span className="font-mono">{order.order_id}</span>
          <Badge variant="secondary">
            <T>{t.state[order.state]}</T>
          </Badge>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="text-sm">
          <p className="font-medium">{order.checkout.items[0]?.name}</p>
          <p className="text-muted-foreground">
            {order.merchant_id} · {formatGel(order.total, locale)}
          </p>
        </div>

        {order.warning && (
          <Alert variant="destructive">
            <AlertDescription className="space-y-2">
              <Ka>{order.warning}</Ka>
              {order.state === "PAYMENT_CREATED" ? (
                // the backend re-reads TBC only for a payment still waiting (service.refresh_payment)
                <Button
                  size="sm"
                  variant="outline"
                  disabled={recheck.isPending}
                  onClick={() => recheck.mutate(order.order_id)}
                >
                  <T>{t.review.recheck}</T>
                </Button>
              ) : (
                <Link
                  to={`/audit?order=${encodeURIComponent(order.order_id)}`}
                  className="block text-sm underline underline-offset-4"
                >
                  <T>{t.review.openAudit}</T>
                </Link>
              )}
            </AlertDescription>
          </Alert>
        )}

        {group === "review" && order.state === "HUMAN_REVIEW" && (
          <DecisionButtons order={order} />
        )}
        {group === "approvals" && (
          <>
            <ApprovalButtons order={order} />
            <PolicyPanel decision={order.decision} onlyFailed />
          </>
        )}

        {order.verdict && (
          <VerdictCard verdict={order.verdict} orderId={order.order_id} />
        )}
        <FraudSignals signals={order.fraud_signals} />

        {bundle.isPending ? (
          <Skeleton className="h-24 w-full" />
        ) : b ? (
          <div className="space-y-3">
            <Badge
              variant="outline"
              className={cn(
                "gap-1",
                b.verification.ok ? "text-success" : "text-destructive",
              )}
            >
              {b.verification.ok ? (
                <ShieldCheck className="size-3.5" aria-hidden />
              ) : (
                <ShieldX className="size-3.5" aria-hidden />
              )}
              <T>
                {b.verification.ok
                  ? t.review.signatures
                  : t.review.signaturesBad}
              </T>
            </Badge>
            {b.verification.problems.length > 0 && (
              <ul className="list-disc pl-5 font-mono text-xs text-destructive">
                {b.verification.problems.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            )}
            <EvidenceVerify key={order.order_id} orderId={order.order_id} />
            {b.bundle.photos_sha256.length > 0 && (
              <div>
                <T as="h3" className="text-xs text-muted-foreground">
                  {t.review.photos}
                </T>
                <ul className="font-mono text-xs break-all">
                  {b.bundle.photos_sha256.map((h, i) => (
                    <li key={`${h}-${i}`}>{h}</li>
                  ))}
                </ul>
              </div>
            )}
            <div>
              <T as="h3" className="mb-1 text-xs text-muted-foreground">
                {t.review.recent}
              </T>
              <ol className="space-y-1 text-xs">
                {b.bundle.audit.slice(-10).map((e) => (
                  <li key={e.seq} className="flex gap-2">
                    <span className="font-mono text-muted-foreground">
                      #{e.seq}
                    </span>
                    <T>{t.actor[actorKind(e.actor)]}</T>
                    <span className="font-mono">{e.action}</span>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

export function ReviewPage() {
  const t = useT();
  const orders = useOrders();
  const [group, setGroup] = useState<Group>("review");
  const [selected, setSelected] = useState<string | null>(null);

  const q = reviewQueue(orders.data ?? []);
  const lists: Record<Group, OrderView[]> = {
    review: q.review,
    approvals: q.approvals,
    flagged: q.flagged,
  };
  const current =
    lists[group].find((o) => o.order_id === selected) ?? lists[group][0];
  // pin the shown order: the 3 s poll re-sorts the queue and must not swap it under the operator
  if (current && current.order_id !== selected) setSelected(current.order_id);

  return (
    <section aria-labelledby="review-title">
      <PageHeader
        id="review-title"
        title={t.pages.reviewTitle}
        lead={t.pages.reviewLead}
      />
      <KillSwitch />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
        <Card size="sm">
          <CardContent>
            <Tabs value={group} onValueChange={(v) => setGroup(v as Group)}>
              <TabsList className="h-auto w-full flex-wrap">
                <TabsTrigger value="review">
                  <T>{t.review.tabReview}</T>{" "}
                  {q.review.length > 0 && `(${q.review.length})`}
                </TabsTrigger>
                <TabsTrigger value="approvals">
                  <T>{t.review.tabApprovals}</T>{" "}
                  {q.approvals.length > 0 && `(${q.approvals.length})`}
                </TabsTrigger>
                <TabsTrigger value="flagged">
                  <T>{t.review.tabFlagged}</T>{" "}
                  {q.flagged.length > 0 && `(${q.flagged.length})`}
                </TabsTrigger>
              </TabsList>
              {(["review", "approvals", "flagged"] as const).map((g) => (
                <TabsContent key={g} value={g}>
                  {orders.isPending ? (
                    <Skeleton className="h-24 w-full" />
                  ) : orders.error && !orders.data ? (
                    <Ka
                      as="p"
                      role="alert"
                      className="py-6 text-center text-sm text-destructive"
                    >
                      {orders.error.message}
                    </Ka>
                  ) : (
                    <OrderList
                      orders={lists[g]}
                      selected={current?.order_id ?? null}
                      onSelect={setSelected}
                    />
                  )}
                </TabsContent>
              ))}
            </Tabs>
          </CardContent>
        </Card>
        <div className="min-w-0">
          {current ? (
            <Detail key={current.order_id} order={current} group={group} />
          ) : (
            <T as="p" className="text-sm text-muted-foreground">
              {t.review.select}
            </T>
          )}
        </div>
      </div>
    </section>
  );
}
