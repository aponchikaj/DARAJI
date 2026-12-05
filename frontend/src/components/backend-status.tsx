import { useHealth } from "@/api/hooks";
import { Ka } from "@/components/ka";
import { Badge } from "@/components/ui/badge";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { S } from "@/lib/strings";
import { cn } from "@/lib/utils";

/** Header badge: payment backend and LLM provider, red when the API is unreachable. */
export function BackendStatus({ className }: { className?: string }) {
  const health = useHealth();

  if (health.isPending) {
    return (
      <Badge variant="outline" className={cn("gap-1.5", className)}>
        <span
          aria-hidden
          className="size-1.5 rounded-full bg-muted-foreground"
        />
        <Ka>{S.backend.checking}</Ka>
      </Badge>
    );
  }

  if (health.isError) {
    return (
      <Badge
        variant="destructive"
        className={cn("gap-1.5", className)}
        role="status"
      >
        <span aria-hidden className="size-1.5 rounded-full bg-current" />
        <Ka>{S.backend.down}</Ka>
      </Badge>
    );
  }

  const h = health.data;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Badge
          variant="outline"
          className={cn("gap-1.5 font-mono", className)}
          role="status"
          tabIndex={0}
        >
          <span
            aria-hidden
            className={cn(
              "size-1.5 rounded-full",
              h.audit_chain_ok ? "bg-primary" : "bg-destructive",
            )}
          />
          {h.payment_mode} · {h.llm}
        </Badge>
      </TooltipTrigger>
      <TooltipContent>
        TBC: {h.tbc_base_url}
        {!h.audit_chain_ok && (
          <>
            {" · "}
            <Ka>{S.backend.chainBroken}</Ka> #{h.audit_broken_at}
          </>
        )}
      </TooltipContent>
    </Tooltip>
  );
}
