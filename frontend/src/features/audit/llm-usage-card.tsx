import { Cpu } from "lucide-react";

import { useLlmUsage } from "@/api/hooks";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

const usd = (x: number) => `$${x.toFixed(4)}`;

/** AI-70: LLM calls of the last 24 h by provider/model/purpose. Cost is an estimate. */
export function LlmUsageCard() {
  const t = useT();
  const usage = useLlmUsage(24);
  const u = t.audit.usage;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-sm">
          <Cpu className="size-4" aria-hidden />
          <T as="h2">{u.title}</T>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        {usage.isPending ? (
          <Skeleton className="h-16 w-full" />
        ) : !usage.data ? ( // first load failed; a failed 30 s poll keeps the table
          <T as="p" className="text-xs text-muted-foreground">
            {u.unavailable}
          </T>
        ) : usage.data.by.length === 0 ? (
          <T as="p" className="text-xs text-muted-foreground">
            {u.empty}
          </T>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[36rem] text-xs">
              <thead>
                <tr className="border-b text-left text-muted-foreground">
                  {[
                    u.provider,
                    u.purpose,
                    u.calls,
                    u.fallback,
                    u.tokens,
                    u.p95,
                    u.cost,
                  ].map((h) => (
                    <th key={h} className="py-1.5 pr-3 font-medium">
                      <T>{h}</T>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="font-mono tabular-nums">
                {usage.data.by.map((r) => (
                  <tr
                    key={`${r.provider}/${r.model}/${r.purpose ?? ""}`}
                    className="border-b"
                  >
                    <td className="py-1.5 pr-3">
                      {r.provider}{" "}
                      <span className="text-muted-foreground">{r.model}</span>
                    </td>
                    <td className="py-1.5 pr-3">{r.purpose ?? "-"}</td>
                    <td className="py-1.5 pr-3">
                      {r.ok_calls}/{r.calls}
                    </td>
                    <td className="py-1.5 pr-3">{r.fallback_calls}</td>
                    <td className="py-1.5 pr-3">
                      {r.tokens_in}/{r.tokens_out}
                    </td>
                    <td className="py-1.5 pr-3">{r.p95_latency_ms} ms</td>
                    <td className="py-1.5 pr-3">{usd(r.cost_usd)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot className="font-mono font-medium tabular-nums">
                <tr>
                  <td className="py-1.5 pr-3" colSpan={2}>
                    <T>{u.total}</T>
                  </td>
                  <td className="py-1.5 pr-3">
                    {usage.data.totals.ok_calls}/{usage.data.totals.calls}
                  </td>
                  <td className="py-1.5 pr-3">
                    {usage.data.totals.fallback_calls}
                  </td>
                  <td className="py-1.5 pr-3">
                    {usage.data.totals.tokens_in}/{usage.data.totals.tokens_out}
                  </td>
                  <td />
                  <td className="py-1.5 pr-3">
                    {usd(usage.data.totals.cost_usd)}
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>
        )}
        <T as="p" className="text-[11px] text-muted-foreground">
          {u.estimate}
        </T>
      </CardContent>
    </Card>
  );
}
