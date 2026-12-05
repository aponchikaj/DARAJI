import { ChevronDown, Loader2, ShieldCheck, ShieldX } from "lucide-react";
import { Fragment, useState } from "react";
import { useSearchParams } from "react-router";

import { useAudit, useVerifyAudit } from "@/api/hooks";
import { Ka } from "@/components/ka";
import type { AuditEntry } from "@/api/schemas";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  ACTOR_KINDS,
  actorKind,
  filterEntries,
  shortHash,
  type ActorKind,
} from "@/features/audit/audit-row";
import { AuditHeadBar } from "@/features/audit/audit-head";
import { LlmUsageCard } from "@/features/audit/llm-usage-card";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";
import { cn } from "@/lib/utils";
import { useUi } from "@/store/ui";

function time(ts: string): string {
  const d = new Date(ts);
  return Number.isNaN(d.getTime())
    ? ts
    : d.toLocaleTimeString("en-GB", { hour12: false });
}

function ChainBadge({
  ok,
  brokenAt,
}: {
  ok: boolean;
  brokenAt: number | null;
}) {
  const t = useT();
  return ok ? (
    <Badge variant="outline" className="gap-1 text-success">
      <ShieldCheck className="size-3.5" aria-hidden />
      <T>{t.audit.chainOk}</T>
    </Badge>
  ) : (
    <Badge variant="destructive" className="gap-1">
      <ShieldX className="size-3.5" aria-hidden />
      <T>{t.audit.chainBroken}</T> #{brokenAt}
    </Badge>
  );
}

function Row({ e }: { e: AuditEntry }) {
  const t = useT();
  const setOrder = useUi((s) => s.setOrder);
  const [open, setOpen] = useState(false);
  const kind = actorKind(e.actor);
  return (
    <Fragment>
      <tr className="border-b align-top hover:bg-muted/40">
        <td className="py-2 pr-3 font-mono text-xs text-muted-foreground">
          #{e.seq}
        </td>
        <td className="py-2 pr-3 font-mono text-xs tabular-nums">
          {time(e.ts)}
        </td>
        <td className="py-2 pr-3">
          <Badge variant={kind === "human" ? "default" : "secondary"}>
            <T>{t.actor[kind]}</T>
          </Badge>
        </td>
        <td className="py-2 pr-3 font-mono text-xs break-all">{e.action}</td>
        <td className="py-2 pr-3 font-mono text-xs">
          {e.order_id && (
            <button
              type="button"
              className="underline underline-offset-2"
              onClick={() => setOrder(e.order_id)}
            >
              {e.order_id}
            </button>
          )}
        </td>
        <td className="py-2 pr-3 font-mono text-xs">
          <Tooltip>
            <TooltipTrigger asChild>
              <span tabIndex={0}>{shortHash(e.hash)}</span>
            </TooltipTrigger>
            <TooltipContent className="max-w-xs font-mono text-[10px] break-all">
              hash {e.hash}
              <br />
              prev {e.prev_hash}
            </TooltipContent>
          </Tooltip>
        </td>
        <td className="py-2 text-right">
          <Button
            variant="ghost"
            size="icon-xs"
            aria-expanded={open}
            aria-label={`${t.audit.details} #${e.seq}`}
            onClick={() => setOpen((o) => !o)}
          >
            <ChevronDown
              className={cn("transition-transform", open && "rotate-180")}
              aria-hidden
            />
          </Button>
        </td>
      </tr>
      {open && (
        <tr className="border-b bg-muted/30">
          <td colSpan={7} className="p-3">
            <pre className="overflow-x-auto text-xs whitespace-pre-wrap">
              {JSON.stringify(e.detail, null, 2)}
            </pre>
          </td>
        </tr>
      )}
    </Fragment>
  );
}

export function AuditPage() {
  const t = useT();
  const [params] = useSearchParams();
  const [orderId, setOrderId] = useState(params.get("order") ?? "");
  const [actor, setActor] = useState<ActorKind | "">("");
  const audit = useAudit();
  const verify = useVerifyAudit();

  const entries = audit.data
    ? filterEntries(audit.data.entries, { orderId, actor })
    : [];

  return (
    <section aria-labelledby="audit-title">
      <PageHeader
        id="audit-title"
        title={t.pages.auditTitle}
        lead={t.pages.auditLead}
      />
      <Card>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            {audit.data && (
              <ChainBadge
                ok={audit.data.chain_ok}
                brokenAt={audit.data.broken_at}
              />
            )}
            {audit.data && (
              <span className="text-xs text-muted-foreground">
                {audit.data.entries.length} <T>{t.audit.entries}</T>
              </span>
            )}
            <Button
              size="sm"
              variant="outline"
              onClick={() => verify.mutate()}
              disabled={verify.isPending}
            >
              {verify.isPending && (
                <Loader2 className="animate-spin" aria-hidden />
              )}
              <T>{t.audit.verify}</T>
            </Button>
            {verify.data && (
              <span className="flex items-center gap-1 text-xs text-muted-foreground">
                <T>{t.audit.fullCheck}</T>
                <ChainBadge
                  ok={verify.data.chainOk}
                  brokenAt={verify.data.brokenAt}
                />
                <span className="font-mono">
                  {time(verify.data.at.toISOString())}
                </span>
              </span>
            )}
          </div>

          <AuditHeadBar />

          <div className="flex flex-wrap gap-2">
            <Input
              value={orderId}
              onChange={(e) => setOrderId(e.target.value)}
              placeholder="ORD-1001"
              aria-label={t.audit.filterOrder}
              className="w-40"
            />
            <div
              className="flex flex-wrap gap-1"
              role="group"
              aria-label={t.audit.actor}
            >
              {(["", ...ACTOR_KINDS] as const).map((k) => (
                <Button
                  key={k || "all"}
                  size="sm"
                  variant={actor === k ? "secondary" : "ghost"}
                  aria-pressed={actor === k}
                  onClick={() => setActor(k)}
                >
                  <T>{k ? t.actor[k] : t.audit.allActors}</T>
                </Button>
              ))}
            </div>
          </div>

          {audit.isPending ? (
            <div className="space-y-2">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-8 w-full" />
              ))}
            </div>
          ) : audit.error && !audit.data ? (
            <Ka as="p" role="alert" className="text-sm text-destructive">
              {audit.error.message}
            </Ka>
          ) : entries.length === 0 ? (
            <T as="p" className="text-sm text-muted-foreground">
              {t.audit.empty}
            </T>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[40rem] text-sm">
                <thead>
                  <tr className="border-b text-left text-xs text-muted-foreground">
                    <th className="py-2 pr-3 font-medium">#</th>
                    <th className="py-2 pr-3 font-medium">
                      <T>{t.audit.time}</T>
                    </th>
                    <th className="py-2 pr-3 font-medium">
                      <T>{t.audit.actor}</T>
                    </th>
                    <th className="py-2 pr-3 font-medium">
                      <T>{t.audit.action}</T>
                    </th>
                    <th className="py-2 pr-3 font-medium">
                      <T>{t.audit.order}</T>
                    </th>
                    <th className="py-2 pr-3 font-medium">
                      <T>{t.audit.hash}</T>
                    </th>
                    <th className="py-2">
                      <span className="sr-only">
                        <T>{t.audit.details}</T>
                      </span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {entries.map((e) => (
                    <Row key={e.seq} e={e} />
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
      <div className="mt-4">
        <LlmUsageCard />
      </div>
    </section>
  );
}
