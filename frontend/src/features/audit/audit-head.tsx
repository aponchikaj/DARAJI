import { Anchor, Copy, ShieldAlert } from "lucide-react";
import { toast } from "sonner";

import { useAuditHead } from "@/api/hooks";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

import { shortHash } from "./audit-row";

/** Current chain head (copy it somewhere the system cannot rewrite) and the newest signed checkpoint. */
export function AuditHeadBar() {
  const t = useT();
  const head = useAuditHead();
  if (!head.data) return null;
  const { seq, hash, checkpoint, anchors_ok, problem } = head.data;

  async function copy() {
    try {
      await navigator.clipboard.writeText(hash);
      toast.success(t.audit.head.copied);
    } catch {
      toast.error(t.audit.head.copyFailed);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md border px-3 py-2 text-xs">
      <T className="text-muted-foreground">{t.audit.head.title}</T>
      <span className="font-mono">#{seq}</span>
      <span className="font-mono" title={hash}>
        {shortHash(hash)}
      </span>
      <Button
        variant="ghost"
        size="icon-xs"
        onClick={copy}
        aria-label={t.audit.head.copy}
      >
        <Copy aria-hidden />
      </Button>
      <span className="ml-auto flex flex-wrap items-center gap-2">
        {!anchors_ok ? (
          <Badge variant="destructive" className="gap-1">
            <ShieldAlert className="size-3" aria-hidden />
            <T>{t.audit.head.problem}</T>
            {problem && <span className="font-mono">{problem}</span>}
          </Badge>
        ) : checkpoint ? (
          <Badge variant="outline" className="gap-1 text-success">
            <Anchor className="size-3" aria-hidden />
            <T>{t.audit.head.checkpoint}</T>
            <span className="font-mono">#{checkpoint.seq}</span>
            <T>{t.audit.head.anchorsOk}</T>
          </Badge>
        ) : (
          <T className="text-muted-foreground">{t.audit.head.noCheckpoint}</T>
        )}
        {checkpoint && (
          <span
            className="font-mono text-muted-foreground"
            title={checkpoint.signed_at}
          >
            {new Date(checkpoint.signed_at).toLocaleString("en-GB", {
              hour12: false,
            })}
          </span>
        )}
      </span>
    </div>
  );
}
