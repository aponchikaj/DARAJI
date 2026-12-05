import { Info, ShieldAlert } from "lucide-react";
import { useState, type ReactNode } from "react";

import { useProductDetail, usePromoDetail } from "@/api/hooks";
import type { CompareItem } from "@/api/schemas";
import { Ka } from "@/components/ka";
import { Button } from "@/components/ui/button";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { Skeleton } from "@/components/ui/skeleton";
import { useLocale, useT } from "@/i18n";
import { T } from "@/i18n/t";
import { formatGel } from "@/lib/format";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt className="text-muted-foreground">
        <T>{label}</T>
      </dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </>
  );
}

function Blocked() {
  const t = useT();
  return (
    <p className="flex items-center gap-1 text-xs text-destructive">
      <ShieldAlert className="size-3.5 shrink-0" aria-hidden />
      <T>{t.compare.details.blocked}</T>
    </p>
  );
}

/** AI-72: typed product and promo fields; merchant free text only when it passed the injection filter. */
export function ProductDetails({ item }: { item: CompareItem }) {
  const t = useT();
  const d = t.compare.details;
  const locale = useLocale();
  const [open, setOpen] = useState(false);
  const product = useProductDetail(item.merchant_id, item.product_id, open);
  const promoId = product.data?.promo_id ?? item.promo_id;
  const promo = usePromoDetail(item.merchant_id, promoId, open);
  const p = product.data;
  const gel = (x: number | null | undefined) =>
    x == null ? "-" : formatGel(x, locale);

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button size="icon-sm" variant="ghost" aria-label={d.open}>
          <Info aria-hidden />
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="end"
        className="max-h-[70dvh] w-80 space-y-3 overflow-y-auto p-3 text-xs"
      >
        {product.isPending ? (
          <div className="space-y-2" aria-busy="true">
            <Skeleton className="h-4 w-40" />
            <Skeleton className="h-16 w-full" />
          </div>
        ) : product.isError ? (
          <Ka as="p" role="alert" className="text-destructive">
            {product.error.message}
          </Ka>
        ) : (
          p && (
            <>
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                <Field label={d.name}>
                  <span lang="ka">{p.name ?? "-"}</span>
                </Field>
                <Field label={d.id}>
                  <span className="font-mono">{p.id ?? item.product_id}</span>
                </Field>
                <Field label={d.model}>
                  <span lang="ka">{p.model ?? "-"}</span>
                </Field>
                <Field label={d.color}>
                  <span lang="ka">{p.color ?? "-"}</span>
                </Field>
                <Field label={d.category}>{p.category ?? "-"}</Field>
                <Field label={t.compare.price}>
                  {gel(p.price)}
                  {p.old_price != null && (
                    <span className="ml-1 text-muted-foreground line-through">
                      {gel(p.old_price)}
                    </span>
                  )}
                </Field>
                <Field label={t.compare.stock}>
                  <T>
                    {p.in_stock == null
                      ? "-"
                      : p.in_stock
                        ? t.compare.inStock
                        : t.compare.outOfStock}
                  </T>
                </Field>
                <Field label={t.compare.delivery}>
                  {p.delivery_days == null ? (
                    "-"
                  ) : (
                    <>
                      {p.delivery_days}{" "}
                      <T>
                        {p.delivery_days === 1 ? t.compare.day : t.compare.days}
                      </T>
                    </>
                  )}
                </Field>
              </dl>
              {p.description_quarantined || p.quarantined ? (
                <Blocked />
              ) : (
                p.description && (
                  <Ka as="p" className="whitespace-pre-wrap">
                    {p.description}
                  </Ka>
                )
              )}
            </>
          )
        )}

        {promoId && (
          <div className="space-y-1 border-t pt-2">
            <p className="font-medium">
              <T>{d.promo}</T> <span className="font-mono">{promoId}</span>
            </p>
            {promo.isPending ? (
              <Skeleton className="h-10 w-full" />
            ) : promo.isError ? (
              <Ka as="p" className="text-destructive">
                {promo.error.message}
              </Ka>
            ) : (
              <>
                <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                  <Field label={d.cashback}>
                    {promo.data.cashback_percent == null
                      ? "-"
                      : `${promo.data.cashback_percent}%`}
                  </Field>
                  <Field label={d.minAmount}>
                    {gel(promo.data.min_amount)}
                  </Field>
                  <Field label={d.cards}>
                    {promo.data.eligible_cards?.join(", ") || "-"}
                  </Field>
                  <Field label={d.excluded}>
                    {promo.data.excluded_categories?.join(", ") || "-"}
                  </Field>
                  <Field label={d.validUntil}>
                    {promo.data.valid_until ?? "-"}
                  </Field>
                </dl>
                {promo.data.text_quarantined ? (
                  <Blocked />
                ) : (
                  promo.data.text && (
                    <Ka as="p" className="whitespace-pre-wrap">
                      {promo.data.text}
                    </Ka>
                  )
                )}
              </>
            )}
          </div>
        )}
      </PopoverContent>
    </Popover>
  );
}
