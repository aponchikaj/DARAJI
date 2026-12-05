import { Link } from "react-router";

import { useMerchants } from "@/api/me.hooks";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { MerchantSummary } from "@/features/platform/merchant-summary";
import { QueryState } from "@/features/platform/query-state";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

export function MerchantsPage() {
  const t = useT();
  const s = t.platform.merchants;
  const list = useMerchants();
  return (
    <section aria-labelledby="merchants-title" className="space-y-4">
      <PageHeader id="merchants-title" title={s.title} lead={s.lead} />
      <QueryState
        query={list}
        empty={s.empty}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <ul className="grid gap-4 sm:grid-cols-2">
            {d.items.map((m) => (
              <li key={m.merchant_id}>
                <Card>
                  <CardHeader>
                    <CardTitle>
                      <Link
                        to={`/merchants/${encodeURIComponent(m.merchant_id)}`}
                        className="underline"
                      >
                        {m.name}
                      </Link>
                    </CardTitle>
                    <CardAction>
                      <Badge variant="secondary">
                        <T>{m.local ? s.local : s.foreign}</T>
                      </Badge>
                    </CardAction>
                  </CardHeader>
                  <CardContent>
                    <MerchantSummary m={m} />
                  </CardContent>
                </Card>
              </li>
            ))}
          </ul>
        )}
      </QueryState>
    </section>
  );
}
