import type { ReactNode } from "react";

import { Label } from "@/components/ui/label";
import { T } from "@/i18n/t";

/** Label above, control, then a hint or an inline error (announced). */
export function Field({
  id,
  label,
  error,
  hint,
  aside,
  children,
}: {
  id: string;
  label: string;
  error?: string;
  hint?: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <Label htmlFor={id}>
          <T>{label}</T>
        </Label>
        {aside}
      </div>
      {children}
      {error ? (
        <T as="p" id={`${id}-error`} role="alert" className="text-sm text-destructive">
          {error}
        </T>
      ) : hint ? (
        <T as="p" id={`${id}-hint`} className="text-xs text-muted-foreground">
          {hint}
        </T>
      ) : null}
    </div>
  );
}
