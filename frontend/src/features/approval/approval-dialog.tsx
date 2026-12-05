import { Loader2 } from "lucide-react";
import { useState } from "react";

import { useApprove, useDeny, useOrder } from "@/api/hooks";
import { Ka } from "@/components/ka";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { PolicyPanel } from "@/features/policy/policy-panel";
import { T, useLocale, useT } from "@/i18n";
import { formatDay, formatGel } from "@/lib/format";
import { useUi } from "@/store/ui";

/**
 * Opens by itself when the current order needs the user's approval (P6/P9 NEEDS_APPROVAL).
 * Escape / outside click closes without acting; the reopen button brings it back.
 */
export function ApprovalDialog() {
  const t = useT();
  const locale = useLocale();
  const orderId = useUi((s) => s.currentOrderId);
  const order = useOrder(orderId).data;
  const approve = useApprove({ silent: true });
  const deny = useDeny({ silent: true });
  const [dismissedFor, setDismissedFor] = useState<string | null>(null);

  if (!order || order.state !== "APPROVAL_PENDING") return null;
  const open = dismissedFor !== order.order_id;
  const busy = approve.isPending || deny.isPending;
  const error = approve.error ?? deny.error;
  const item = order.checkout.items[0];

  return (
    <>
      {!open && (
        <Button variant="secondary" onClick={() => setDismissedFor(null)}>
          <T>{t.approval.reopen}</T>
        </Button>
      )}
      <Dialog
        open={open}
        onOpenChange={(o) => !o && !busy && setDismissedFor(order.order_id)}
      >
        <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>
              <T>{t.approval.title}</T>
            </DialogTitle>
            <DialogDescription>
              <T>{t.approval.lead}</T>
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-1 rounded-lg bg-muted/50 p-3 text-sm">
            <p className="font-medium">{item?.name}</p>
            <p className="text-muted-foreground">
              {order.merchant_id} ·{" "}
              <T>{formatDay(order.checkout.delivery_by, locale)}</T>
            </p>
            <p className="text-lg font-semibold tabular-nums">
              {formatGel(order.total, locale)}
            </p>
          </div>

          <PolicyPanel decision={order.decision} onlyFailed />

          {error && (
            <Alert variant="destructive">
              <AlertDescription>
                <Ka>{error.message}</Ka>
              </AlertDescription>
            </Alert>
          )}

          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => deny.mutate(order.order_id)}
              disabled={busy}
            >
              {deny.isPending && (
                <Loader2 className="animate-spin" aria-hidden />
              )}
              <T>{t.approval.reject}</T>
            </Button>
            <Button
              onClick={() => approve.mutate(order.order_id)}
              disabled={busy}
            >
              {approve.isPending && (
                <Loader2 className="animate-spin" aria-hidden />
              )}
              <T>{t.approval.approve}</T>
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
