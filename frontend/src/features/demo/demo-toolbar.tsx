import {
  FastForward,
  Loader2,
  PackageCheck,
  PackageX,
  RotateCcw,
  TimerReset,
} from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import {
  useDemoDeliver,
  useDemoReset,
  useFastForward,
  useCurrentOrder,
} from "@/api/hooks";
import {
  AdminLockHint,
  AdminTokenDialog,
} from "@/components/admin-token-dialog";
import { Button } from "@/components/ui/button";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";
import { useUi } from "@/store/ui";

import { demoActions } from "./availability";

/** Header button + Shift+D shortcut. Also hosts the operator token dialog (always mounted). */
export function DemoToggle() {
  const t = useT();
  const open = useUi((s) => s.demoToolbarOpen);
  const toggle = useUi((s) => s.toggleDemoToolbar);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const el = e.target as HTMLElement | null;
      if (
        el &&
        (el.isContentEditable ||
          ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName))
      )
        return;
      if (e.shiftKey && e.key.toLowerCase() === "d") toggle();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggle]);

  return (
    <>
      <AdminTokenDialog />
      <Button
        variant={open ? "secondary" : "ghost"}
        size="sm"
        aria-pressed={open}
        aria-keyshortcuts="Shift+D"
        title={t.demo.shortcut}
        onClick={toggle}
      >
        <FastForward aria-hidden />
        <T>{t.demo.toggle}</T>
      </Button>
    </>
  );
}

/** Demo shortcuts for the pitch: deliver, fast-forward the timers, restart. */
export function DemoToolbar() {
  const t = useT();
  const open = useUi((s) => s.demoToolbarOpen);
  const orderId = useUi((s) => s.currentOrderId);
  const order = useCurrentOrder(open).data; // closed: cache only, no 2 s poll on every page
  const deliver = useDemoDeliver();
  const forward = useFastForward();
  const reset = useDemoReset();
  const [armed, setArmed] = useState(false);

  if (!open) return null;
  const can = demoActions(order);
  const busy = deliver.isPending || forward.isPending || reset.isPending;
  const ok = () => toast.success(t.demo.done);

  return (
    <div
      role="region"
      aria-label={t.demo.title}
      className="border-b bg-muted/50"
    >
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-2 px-4 py-2">
        <span className="text-xs text-muted-foreground">
          <T>{t.demo.order}</T>:{" "}
          <span className="font-mono">{orderId ?? "—"}</span>
        </span>
        <AdminLockHint />
        <Button
          size="sm"
          variant="outline"
          disabled={!can.deliver || busy}
          onClick={() =>
            orderId && deliver.mutate({ orderId }, { onSuccess: ok })
          }
        >
          <PackageCheck aria-hidden />
          <T>{t.demo.deliver}</T>
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={!can.deliver || busy}
          onClick={() =>
            orderId &&
            deliver.mutate({ orderId, damaged: true }, { onSuccess: ok })
          }
        >
          <PackageX aria-hidden />
          <T>{t.demo.deliverDamaged}</T>
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={!can.autoCapture || busy}
          onClick={() =>
            orderId &&
            forward.mutate(
              { orderId, timer: "auto_capture" },
              { onSuccess: ok },
            )
          }
        >
          <FastForward aria-hidden />
          <T>{t.demo.autoCapture}</T>
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={!can.holdExpiry || busy}
          onClick={() =>
            orderId &&
            forward.mutate({ orderId, timer: "hold_expiry" }, { onSuccess: ok })
          }
        >
          <TimerReset aria-hidden />
          <T>{t.demo.holdExpiry}</T>
        </Button>
        <Button
          size="sm"
          variant={armed ? "destructive" : "ghost"}
          className="ml-auto"
          disabled={busy}
          onBlur={() => setArmed(false)}
          onClick={() => {
            if (!armed) return setArmed(true);
            setArmed(false);
            reset.mutate(undefined, {
              onSuccess: () => toast.success(t.demo.resetDone),
            });
          }}
        >
          {reset.isPending ? (
            <Loader2 className="animate-spin" aria-hidden />
          ) : (
            <RotateCcw aria-hidden />
          )}
          <T>{armed ? t.demo.resetConfirm : t.demo.reset}</T>
        </Button>
      </div>
    </div>
  );
}
