import { TriangleAlert } from "lucide-react";

import { useHealth } from "@/api/hooks";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

/** Red bar under the header, only when something is wrong: server down or audit chain broken. */
export function BackendAlert() {
  const t = useT();
  const health = useHealth();

  const problem = health.isError
    ? t.backend.down
    : health.data && !health.data.audit_chain_ok
      ? `${t.backend.chainBroken} #${health.data.audit_broken_at}`
      : null;
  if (!problem) return null;

  return (
    <div role="alert" className="border-b bg-destructive/10 text-destructive">
      <div className="mx-auto flex max-w-6xl items-center gap-2 px-4 py-2 text-sm">
        <TriangleAlert className="size-4 shrink-0" aria-hidden />
        <T>{problem}</T>
      </div>
    </div>
  );
}
