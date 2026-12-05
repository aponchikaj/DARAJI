import { Link, useParams } from "react-router";
import { toast } from "sonner";

import { useIsOperator, useMeMutation, useMerchant } from "@/api/me.hooks";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { MerchantSummary } from "@/features/platform/merchant-summary";
import { useFmt } from "@/features/platform/format";
import { EmptyState, QueryState } from "@/features/platform/query-state";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

export function MerchantDetailPage() {
  const t = useT();
  const s = t.platform.merchants;
  const fmt = useFmt();
  const { id = "" } = useParams();
  const merchant = useMerchant(id);
  const operator = useIsOperator();
  const hide = useMeMutation("hideReview");
  return (
    <section aria-labelledby="merchant-title" className="space-y-4">
      <PageHeader
        id="merchant-title"
        title={merchant.data?.name ?? s.title}
        lead={s.lead}
      />
      <Button asChild variant="link" className="px-0">
        <Link to="/merchants">
          <T>{t.platform.common.back}</T>
        </Link>
      </Button>
      <QueryState query={merchant}>
        {(m) => (
          <div className="space-y-6">
            <Badge variant="secondary">
              <T>{m.local ? s.local : s.foreign}</T>
            </Badge>
            <section className="space-y-2">
              <T as="h2" className="text-lg font-semibold">
                {s.trust}
              </T>
              <MerchantSummary m={m} />
            </section>
            <section className="space-y-2">
              <T as="h2" className="text-lg font-semibold">
                {s.reviews}
              </T>
              {m.reviews.length === 0 ? (
                <EmptyState text={s.noReviews} />
              ) : (
                <ul className="space-y-3">
                  {m.reviews.map((r) => (
                    <li key={r.id} className="space-y-1 border-b pb-2 text-sm">
                      <p>
                        {"★".repeat(r.rating)}
                        {"☆".repeat(5 - r.rating)}{" "}
                        <span className="text-muted-foreground">
                          {fmt.day(r.created_at)}
                        </span>
                      </p>
                      {r.comment && (
                        <p className="whitespace-pre-wrap">{r.comment}</p>
                      )}
                      {operator && (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={hide.isPending}
                          onClick={() =>
                            hide.mutate(r.id, {
                              onSuccess: () => toast.success(s.hidden),
                            })
                          }
                        >
                          <T>{s.hide}</T>
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        )}
      </QueryState>
    </section>
  );
}
