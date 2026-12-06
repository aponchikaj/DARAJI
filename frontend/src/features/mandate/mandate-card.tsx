import { FileSignature, Loader2, ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";

import { useConfirmMandate, useCurrentMandate } from "@/api/hooks";
import type { OpenMandate } from "@/api/schemas";
import { Ka } from "@/components/ka";
import { useLocale, useT } from "@/i18n";
import { T } from "@/i18n/t";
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

import { useCategoryOptions } from "./categories";

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b py-2 last:border-0">
      <T as="div" className="text-sm text-muted-foreground">
        {label}
      </T>
      <div className="text-right text-sm font-medium">{children}</div>
    </div>
  );
}

function StatusBadge({ status }: { status: OpenMandate["status"] }) {
  const t = useT();
  const variant =
    status === "active"
      ? "default"
      : status === "draft"
        ? "secondary"
        : "outline";
  return (
    <Badge variant={variant}>
      <T>{t.mandate[status]}</T>
    </Badge>
  );
}

/** The mandate the agent works under: terms, status, and the user's signature. */
export function MandateCard({ onNew }: { onNew?: () => void }) {
  const t = useT();
  const locale = useLocale();
  const { label: categoryLabel } = useCategoryOptions();
  const mandate = useCurrentMandate();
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
        {onNew && (
          <CardFooter>
            <Button variant="outline" onClick={onNew}>
              <T>{t.mandate.newMandate}</T>
            </Button>
          </CardFooter>
        )}
      </Card>
    );
  }

  const m = mandate.data;
  const terms = m.terms;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <FileSignature className="size-4" aria-hidden />
          <T as="h2">{t.mandate.cardTitle}</T>
          <span className="font-mono text-xs text-muted-foreground">
            {m.mandate_id}
          </span>
        </CardTitle>
        <CardAction>
          <StatusBadge status={m.status} />
        </CardAction>
      </CardHeader>
      <CardContent>
        {terms.description_ka && (
          <Ka as="p" className="mb-2 text-sm">
            {terms.description_ka}
          </Ka>
        )}
        <Row label={t.mandate.maxAmount}>
          {formatGel(terms.max_amount, locale)}
        </Row>
        <Row label={t.mandate.categories}>
          <T>{terms.categories.map(categoryLabel).join(", ")}</T>
        </Row>
        <Row label={t.mandate.deadline}>
          <T>{formatDay(terms.deadline, locale)}</T>
        </Row>
        <Row label={t.mandate.autoApprove}>
          {formatGel(terms.auto_approve_limit, locale)}
        </Row>
        <Row label={t.mandate.autoRefund}>
          {formatGel(terms.auto_refund_limit, locale)}
        </Row>
        <Row label={t.mandate.cashback}>
          <T>{terms.require_cashback ? t.mandate.yes : t.mandate.no}</T>
        </Row>
        {m.jwt && (
          <Row label={t.mandate.signed}>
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
                <T>{t.mandate.signedHint}</T>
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
              <T>{t.mandate.sign}</T>
            </Button>
          )}
          {onNew && (
            <Button variant="outline" onClick={onNew}>
              <T>{t.mandate.newMandate}</T>
            </Button>
          )}
        </CardFooter>
      )}
    </Card>
  );
}
