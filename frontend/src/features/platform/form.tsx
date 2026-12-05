// Small form pieces for the platform pages (layout is the design session's job).
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { T } from "@/i18n/t";

export { Field } from "@/features/auth/field";

export function Submit({
  busy,
  label,
  busyLabel,
}: {
  busy: boolean;
  label: string;
  busyLabel: string;
}) {
  return (
    <Button type="submit" disabled={busy}>
      <T>{busy ? busyLabel : label}</T>
    </Button>
  );
}

export function FormSection({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <section className="space-y-4">
      <T as="h2" className="text-lg font-semibold">
        {title}
      </T>
      {children}
    </section>
  );
}
