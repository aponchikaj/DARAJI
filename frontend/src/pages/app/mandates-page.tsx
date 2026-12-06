import { flatItems, useMyMandates } from "@/api/me.hooks";
import { PageHeader } from "@/components/page-header";
import { Ka } from "@/components/ka";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { useCategoryOptions } from "@/features/mandate/categories";
import { useFmt } from "@/features/platform/format";
import {
  EmptyState,
  LoadMore,
  QueryState,
} from "@/features/platform/query-state";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

export function MandatesPage() {
  const t = useT();
  const m = t.platform.mandates;
  const fmt = useFmt();
  const mandates = useMyMandates();
  const { label: categoryLabel } = useCategoryOptions();
  return (
    <section aria-labelledby="mandates-title" className="space-y-4">
      <PageHeader id="mandates-title" title={m.title} lead={m.lead} />
      <QueryState query={mandates}>
        {(data) => {
          const items = flatItems(data.pages);
          if (items.length === 0) return <EmptyState text={m.empty} />;
          return (
            <>
              <ul className="space-y-3">
                {items.map((md) => (
                  <li key={md.mandate_id}>
                    <Card>
                      <CardHeader>
                        <CardTitle>{md.mandate_id}</CardTitle>
                        <CardAction>
                          <Badge variant="secondary">
                            <T>{m.status[md.status]}</T>
                          </Badge>
                        </CardAction>
                      </CardHeader>
                      <CardContent className="space-y-2 text-sm">
                        {md.terms.description_ka && (
                          <Ka as="p">{md.terms.description_ka}</Ka>
                        )}
                        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
                          <dt>
                            <T>{m.max}</T>
                          </dt>
                          <dd>{fmt.gel(md.terms.max_amount)}</dd>
                          <dt>
                            <T>{m.deadline}</T>
                          </dt>
                          <dd>{fmt.day(md.terms.deadline)}</dd>
                          <dt>
                            <T>{m.categories}</T>
                          </dt>
                          <dd>
                            {md.terms.categories
                              .map(categoryLabel)
                              .join(", ") || "—"}
                          </dd>
                          <dt>
                            <T>{m.autoApprove}</T>
                          </dt>
                          <dd>{fmt.gel(md.terms.auto_approve_limit)}</dd>
                          <dt>
                            <T>{m.autoRefund}</T>
                          </dt>
                          <dd>{fmt.gel(md.terms.auto_refund_limit)}</dd>
                          {md.terms.require_cashback && (
                            <>
                              <dt>
                                <T>{m.cashback}</T>
                              </dt>
                              <dd>✓</dd>
                            </>
                          )}
                        </dl>
                      </CardContent>
                    </Card>
                  </li>
                ))}
              </ul>
              <LoadMore {...mandates} />
            </>
          );
        }}
      </QueryState>
    </section>
  );
}
