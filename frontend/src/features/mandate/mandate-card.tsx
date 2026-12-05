import { FileSignature, Loader2, ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";

import { useConfirmMandate, useMandate } from "@/api/hooks";
import type { OpenMandate } from "@/api/schemas";
import { Ka } from "@/components/ka";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { formatDay, formatGel, shortSig } from "@/lib/format";
import { S } from "@/lib/strings";

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b py-2 last:border-0">
      <Ka as="div" className="text-sm text-muted-foreground">
        {label}
      </Ka>
      <div className="text-right text-sm font-medium">{children}</div>
    </div>
  );
}

function StatusBadge({ status }: { status: OpenMandate["status"] }) {
  const variant =
    status === "active"
      ? "default"
      : status === "draft"
        ? "secondary"
        : "outline";
  return (
    <Badge variant={variant}>
      <Ka>{S.mandate[status]}</Ka>
    </Badge>
  );
}

/** The mandate the agent works under: terms, status, and the user's signature. */
export function MandateCard({
  mandateId,
  onNew,
}: {
  mandateId: string;
  onNew?: () => void;
}) {
  const mandate = useMandate(mandateId);
  const confirm = useConfirmMandate();

  if (mandate.isPending) return <Skeleton className="h-64 w-full rounded-xl" />;
  if (mandate.isError) {
    return (
      <Card>
        <CardContent>
          <Ka as="p" className="text-sm text-destructive" role="alert">
            {mandate.error.message}
          </Ka>
        </CardContent>
      </Card>
    );
  }

  const m = mandate.data;
  const t = m.terms;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <FileSignature className="size-4" aria-hidden />
          <Ka as="h2">{S.mandate.cardTitle}</Ka>
          <span className="font-mono text-xs text-muted-foreground">
            {m.mandate_id}
          </span>
        </CardTitle>
        <CardAction>
          <StatusBadge status={m.status} />
        </CardAction>
      </CardHeader>
      <CardContent>
        {t.description_ka && (
          <Ka as="p" className="mb-2 text-sm">
            {t.description_ka}
          </Ka>
        )}
        <Row label={S.mandate.maxAmount}>{formatGel(t.max_amount)}</Row>
        <Row label={S.mandate.categories}>
          <Ka>{t.categories.map((c) => S.category[c] ?? c).join(", ")}</Ka>
        </Row>
        <Row label={S.mandate.deadline}>
          <Ka>{formatDay(t.deadline)}</Ka>
        </Row>
        <Row label={S.mandate.autoApprove}>
          {formatGel(t.auto_approve_limit)}
        </Row>
        <Row label={S.mandate.autoRefund}>{formatGel(t.auto_refund_limit)}</Row>
        <Row label={S.mandate.cashback}>
          <Ka>{t.require_cashback ? S.mandate.yes : S.mandate.no}</Ka>
        </Row>
        {m.jwt && (
          <Row label={S.mandate.signed}>
            <Tooltip>
              <TooltipTrigger asChild>
                <Badge
                  variant="outline"
                  className="gap-1 font-mono"
                  tabIndex={0}
                >
                  <ShieldCheck className="size-3" aria-hidden />…
                  {shortSig(m.jwt)}
                </Badge>
              </TooltipTrigger>
              <TooltipContent>
                <Ka>{S.mandate.signedHint}</Ka>
              </TooltipContent>
            </Tooltip>
          </Row>
        )}
      </CardContent>
      {(m.status === "draft" || onNew) && (
        <CardFooter className="flex flex-wrap gap-2">
          {m.status === "draft" && (
            <Button
              onClick={() => confirm.mutate({ mandateId: m.mandate_id })}
              disabled={confirm.isPending}
            >
              {confirm.isPending && (
                <Loader2 className="animate-spin" aria-hidden />
              )}
              <Ka>{S.mandate.sign}</Ka>
            </Button>
          )}
          {onNew && (
            <Button variant="outline" onClick={onNew}>
              <Ka>{S.mandate.newMandate}</Ka>
            </Button>
          )}
        </CardFooter>
      )}
    </Card>
  );
}
