// "Verify evidence": re-checks the AP2 chain of one order link by link (GET /api/orders/{id}/verify).
import { CheckCircle2, Loader2, ShieldCheck, XCircle } from "lucide-react";

import { useVerifyEvidence } from "@/api/hooks";
import type { EvidenceCheck } from "@/api/schemas";
import { Ka } from "@/components/ka";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";
import { cn } from "@/lib/utils";

import { orderChecks } from "./evidence-checks";

function CheckRow({ check }: { check: EvidenceCheck }) {
  const t = useT();
  // short label from the dictionary; an id the UI does not know yet falls back to the backend's Georgian label
  const labels: Record<string, string> = t.review.verifyChecks;
  const label = labels[check.id];
  const Icon = check.ok ? CheckCircle2 : XCircle;
  return (
    <li className="flex gap-2">
      <Icon
        className={cn(
          "mt-0.5 size-4 shrink-0",
          check.ok ? "text-success" : "text-destructive",
        )}
        aria-label={check.ok ? "ok" : "fail"}
      />
      <div className="min-w-0 space-y-0.5">
        {label ? (
          <T as="p" className="text-sm">
            {label}
          </T>
        ) : (
          <Ka as="p" className="text-sm">
            {check.label_ka}
          </Ka>
        )}
        {check.detail_ka && (
          <Ka
            as="p"
            className={cn(
              "text-xs break-words",
              check.ok ? "text-muted-foreground" : "text-destructive",
            )}
          >
            {check.detail_ka}
          </Ka>
        )}
      </div>
    </li>
  );
}

export function EvidenceVerify({ orderId }: { orderId: string }) {
  const t = useT();
  const verify = useVerifyEvidence(orderId);
  const result = verify.data;

  return (
    <div className="space-y-2 rounded-lg border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <T as="h3" className="text-sm font-medium">
          {t.review.verifyTitle}
        </T>
        <Button
          size="sm"
          variant="outline"
          disabled={verify.isFetching}
          onClick={() => void verify.refetch()}
        >
          {verify.isFetching ? (
            <Loader2 className="size-4 animate-spin" aria-hidden />
          ) : (
            <ShieldCheck className="size-4" aria-hidden />
          )}
          <T>
            {verify.isFetching ? t.review.verifyRunning : t.review.verifyButton}
          </T>
        </Button>
      </div>
      <T as="p" className="text-xs text-muted-foreground">
        {t.review.verifyNote}
      </T>

      {verify.isFetching && !result ? (
        <Skeleton className="h-32 w-full" />
      ) : verify.isError ? (
        <T as="p" className="text-sm text-destructive" role="alert">
          {t.review.verifyError}
        </T>
      ) : result ? (
        <div className="space-y-2" aria-live="polite">
          <Badge
            variant="outline"
            className={cn(
              "gap-1",
              result.ok ? "text-success" : "text-destructive",
            )}
          >
            {result.ok ? (
              <CheckCircle2 className="size-3.5" aria-hidden />
            ) : (
              <XCircle className="size-3.5" aria-hidden />
            )}
            <T>{result.ok ? t.review.verifyOk : t.review.verifyBad}</T>
          </Badge>
          <ul className="space-y-2">
            {orderChecks(result.checks).map((c) => (
              <CheckRow key={c.id} check={c} />
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}
