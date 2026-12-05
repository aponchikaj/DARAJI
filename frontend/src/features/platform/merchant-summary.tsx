import type { Merchant } from "@/api/me.schemas";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";
import { fill } from "@/lib/format";

/** Rating and trust counters for one shop (list card and detail page). */
export function MerchantSummary({ m }: { m: Merchant }) {
  const t = useT();
  const s = t.platform.merchants;
  return (
    <div className="space-y-2 text-sm">
      <p>
        {m.rating_avg === null || m.rating_count === 0 ? (
          <T>{s.noRating}</T>
        ) : (
          <T>
            {fill(s.rating, {
              avg: m.rating_avg.toFixed(1),
              n: m.rating_count,
            })}
          </T>
        )}
      </p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        <dt>
          <T>{s.orders}</T>
        </dt>
        <dd>{m.trust.orders}</dd>
        <dt>
          <T>{s.blockedInjections}</T>
        </dt>
        <dd>{m.trust.blocked_injections}</dd>
        <dt>
          <T>{s.fakeDiscounts}</T>
        </dt>
        <dd>{m.trust.fake_discounts}</dd>
        <dt>
          <T>{s.fakeStock}</T>
        </dt>
        <dd>{m.trust.fake_stock}</dd>
      </dl>
    </div>
  );
}
