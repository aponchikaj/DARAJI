import { KeyRound, Lock } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { registerTokenPrompt } from "@/api/admin-token";
import { useHealth } from "@/api/hooks";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

/**
 * AI-65: asks the operator for the token when an admin/demo call returns 401.
 * Mount once (header). The api client stores the answer in sessionStorage and retries.
 */
export function AdminTokenDialog() {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [rejected, setRejected] = useState(false);
  const [value, setValue] = useState("");
  const resolver = useRef<((v: string | null) => void) | null>(null);

  useEffect(
    () =>
      registerTokenPrompt(
        (wasRejected) =>
          new Promise((resolve) => {
            resolver.current = resolve;
            setRejected(wasRejected);
            setValue("");
            setOpen(true);
          }),
      ),
    [],
  );

  function finish(answer: string | null) {
    resolver.current?.(answer);
    resolver.current = null;
    setValue("");
    setOpen(false);
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    const v = value.trim();
    if (v) finish(v);
  }

  return (
    <Dialog open={open} onOpenChange={(o) => !o && finish(null)}>
      <DialogContent>
        <form onSubmit={submit} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>
              <T>{t.admin.tokenTitle}</T>
            </DialogTitle>
            <DialogDescription>
              <T>{rejected ? t.admin.tokenWrong : t.admin.tokenHint}</T>
            </DialogDescription>
          </DialogHeader>
          <div className="grid gap-2">
            <Label htmlFor="admin-token">
              <T>{t.admin.tokenLabel}</T>
            </Label>
            <Input
              id="admin-token"
              type="password"
              autoComplete="off"
              autoFocus
              value={value}
              aria-invalid={rejected || undefined}
              onChange={(e) => setValue(e.target.value)}
            />
          </div>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => finish(null)}
            >
              <T>{t.admin.cancel}</T>
            </Button>
            <Button type="submit" disabled={!value.trim()}>
              <KeyRound aria-hidden />
              <T>{t.admin.tokenSave}</T>
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Small "admin locked" hint: shown only when the backend requires the operator token. */
export function AdminLockHint() {
  const t = useT();
  const health = useHealth();
  if (health.data?.admin_open !== false) return null;
  return (
    <Badge variant="outline" title={t.admin.lockedHint}>
      <Lock aria-hidden />
      <T>{t.admin.locked}</T>
    </Badge>
  );
}
