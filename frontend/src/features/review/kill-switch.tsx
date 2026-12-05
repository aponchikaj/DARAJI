import { Loader2, OctagonX, PlayCircle } from "lucide-react";
import { useState } from "react";

import { useHealth, usePaymentsSwitch } from "@/api/hooks";
import { AdminLockHint } from "@/components/admin-token-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

/** Human oversight: one switch stops every new payment hold (policy rule K1). Audited on the backend. */
export function KillSwitch() {
  const t = useT();
  const health = useHealth();
  const toggle = usePaymentsSwitch();
  const [confirming, setConfirming] = useState(false);
  const enabled = health.data?.payments_enabled ?? true;

  return (
    <div className="mb-6 flex flex-wrap items-center gap-3 rounded-lg border p-3">
      <T as="span" className="text-sm font-medium">
        {t.review.killTitle}
      </T>
      <Badge variant={enabled ? "secondary" : "destructive"}>
        <T>{enabled ? t.review.killActive : t.review.killStopped}</T>
      </Badge>
      <AdminLockHint />
      <div className="ms-auto">
        {enabled ? (
          <Button
            variant="destructive"
            size="sm"
            onClick={() => setConfirming(true)}
            disabled={toggle.isPending || !health.data}
          >
            <OctagonX aria-hidden />
            <T>{t.review.killStop}</T>
          </Button>
        ) : (
          <Button
            variant="outline"
            size="sm"
            onClick={() => toggle.mutate({ enabled: true })}
            disabled={toggle.isPending}
          >
            {toggle.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <PlayCircle aria-hidden />
            )}
            <T>{t.review.killResume}</T>
          </Button>
        )}
      </div>
      <Dialog open={confirming} onOpenChange={setConfirming}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              <T>{t.review.killStop}</T>
            </DialogTitle>
            <DialogDescription>
              <T>{t.review.killConfirm}</T>
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirming(false)}>
              <T>{t.review.cancel}</T>
            </Button>
            <Button
              variant="destructive"
              disabled={toggle.isPending}
              onClick={() =>
                toggle.mutate(
                  { enabled: false, reason: "human console" },
                  { onSuccess: () => setConfirming(false) },
                )
              }
            >
              <T>{t.review.killStop}</T>
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
