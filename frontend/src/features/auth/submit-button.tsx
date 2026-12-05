import { Loader2 } from "lucide-react";
import type { ComponentProps } from "react";

import { Button } from "@/components/ui/button";
import { T } from "@/i18n/t";

/** Primary form button: keeps its width while busy, ignores repeat clicks. */
export function SubmitButton({
  busy,
  label,
  busyLabel,
  ...rest
}: ComponentProps<typeof Button> & { busy: boolean; label: string; busyLabel: string }) {
  return (
    <Button type="submit" size="lg" className="w-full" aria-disabled={busy} {...rest} onClick={(e) => busy && e.preventDefault()}>
      {busy && <Loader2 className="animate-spin" aria-hidden />}
      <T>{busy ? busyLabel : label}</T>
    </Button>
  );
}
