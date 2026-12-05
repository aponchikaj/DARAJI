import { CircleDashed, ShieldAlert, ShieldCheck, ShieldX } from "lucide-react";

import type { Decision, Outcome } from "@/api/schemas";
import { Ka } from "@/components/ka";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";
import { cn } from "@/lib/utils";

import { policyRows, type RowStatus } from "./policy-rows";

const ROW: Record<RowStatus, { Icon: typeof ShieldCheck; tone: string }> = {
  pass: { Icon: ShieldCheck, tone: "text-success" },
  approval: { Icon: ShieldAlert, tone: "text-warning" },
  deny: { Icon: ShieldX, tone: "text-destructive" },
  unchecked: { Icon: CircleDashed, tone: "text-muted-foreground" },
};

export function OutcomeBadge({
  outcome,
  className,
}: {
  outcome: Outcome;
  className?: string;
}) {
  const t = useT();
  const { Icon, tone } =
    ROW[
      outcome === "ALLOW" ? "pass" : outcome === "DENY" ? "deny" : "approval"
    ];
  return (
    <Badge variant="outline" className={cn("gap-1", tone, className)}>
      <Icon className="size-3.5" aria-hidden />
      <T>{t.policy[outcome]}</T>
    </Badge>
  );
}

/** P1-P10, P12, V1, K1 as decided by the deterministic policy engine. Icon + text + color, never color alone. */
export function PolicyPanel({
  decision,
  onlyFailed = false,
}: {
  decision: Decision | null;
  onlyFailed?: boolean;
}) {
  const t = useT();
  const rows = policyRows(decision).filter(
    (r) => !onlyFailed || r.status === "deny" || r.status === "approval",
  );

  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>
          <T as="h2">{t.policy.title}</T>
        </CardTitle>
        <CardDescription>
          <T>{decision ? t.policy.caption : t.policy.empty}</T>
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-2">
        {decision && <OutcomeBadge outcome={decision.outcome} />}
        <ul className="divide-y" data-policy-list>
          {rows.map((r) => {
            const { Icon, tone } = ROW[r.status];
            return (
              <li key={r.code} data-rule className="flex gap-3 py-2">
                <Icon
                  className={cn("mt-0.5 size-4 shrink-0", tone)}
                  aria-hidden
                />
                <div className="min-w-0 flex-1">
                  <div className="flex items-baseline gap-2 text-sm">
                    <span className="font-mono text-xs text-muted-foreground">
                      {r.code}
                    </span>
                    <T className="font-medium">{t.rule[r.code]}</T>
                    <T className={cn("ml-auto shrink-0 text-xs", tone)}>
                      {t.policy[r.status]}
                    </T>
                  </div>
                  {r.reason && r.status !== "pass" && (
                    <Ka as="p" className="mt-0.5 text-sm text-muted-foreground">
                      {r.reason}
                    </Ka>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </CardContent>
    </Card>
  );
}
