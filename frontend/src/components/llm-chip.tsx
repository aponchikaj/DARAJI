import { Cpu, PowerOff, TriangleAlert } from "lucide-react";

import { useHealth } from "@/api/hooks";
import { Badge } from "@/components/ui/badge";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";
import { cn } from "@/lib/utils";

import { chipState, providerName } from "./llm-chip-state";

/** Header chip: which model the shopping agent is on (primary, backup, or none). Informational only. */
export function LlmChip({ className }: { className?: string }) {
  const t = useT();
  const health = useHealth();
  if (!health.data) return null;

  const h = health.data;
  const s = h.llm_status ?? null;
  const state = chipState(h);
  const primary = providerName(s?.primary ?? h.llm);
  const backup = providerName(s?.backup ?? h.llm_fallback);

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Badge
          variant={state === "primary" ? "secondary" : "outline"}
          tabIndex={0}
          className={cn(
            "gap-1",
            state === "backup" && "text-warning",
            state === "off" && "text-muted-foreground",
            className,
          )}
        >
          {state === "backup" ? (
            <TriangleAlert className="size-3" aria-hidden />
          ) : state === "off" ? (
            <PowerOff className="size-3" aria-hidden />
          ) : (
            <Cpu className="size-3" aria-hidden />
          )}
          {state === "primary" && <span lang="en">{primary}</span>}
          {state === "backup" && (
            <>
              <T>{t.llm.backup}</T> <span lang="en">{backup}</span>
            </>
          )}
          {state === "off" && <T>{t.llm.off}</T>}
        </Badge>
      </TooltipTrigger>
      <TooltipContent>
        {state === "off" ? (
          <T>{t.llm.offHint}</T>
        ) : (
          <ul className="space-y-0.5">
            <li>
              <T>{t.llm.agentModel}</T>: <span lang="en">{primary}</span>
            </li>
            {s?.backup && (
              <li>
                <T>{t.llm.backupModel}</T>: <span lang="en">{backup}</span>
              </li>
            )}
            {s && (
              <li>
                <T>{t.llm.fallbacks}</T>:{" "}
                <span className="tabular-nums">{s.fallbacks}</span>
              </li>
            )}
            {s?.breaker_open && (
              <li>
                <T>{t.llm.breakerOpen}</T>
              </li>
            )}
          </ul>
        )}
      </TooltipContent>
    </Tooltip>
  );
}
