import {
  Ban,
  Loader2,
  PackageX,
  ScanSearch,
  Search,
  ShieldAlert,
  ShieldCheck,
  Truck,
} from "lucide-react";
import { useState } from "react";

import { ApiError } from "@/api/client";
import {
  isSettled,
  useCompare,
  useCurrentMandate,
  useCurrentOrder,
  usePurchase,
} from "@/api/hooks";
import type { CompareItem } from "@/api/schemas";
import { Ka } from "@/components/ka";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useLocale, useT } from "@/i18n";
import { T } from "@/i18n/t";
import { formatGel } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useUi } from "@/store/ui";

import { discountView } from "./discount";
import { ProductDetails } from "./product-details";
import { ResearchDialog } from "./research-dialog";

const key = (i: Pick<CompareItem, "merchant_id" | "product_id">) =>
  `${i.merchant_id}/${i.product_id}`;

function Row({
  item,
  picked,
  fakeStock,
  canBuy,
  buying,
  onBuy,
  onResearch,
}: {
  item: CompareItem;
  picked: boolean;
  fakeStock: boolean;
  canBuy: boolean;
  buying: boolean;
  onBuy: () => void;
  onResearch: () => void;
}) {
  const t = useT();
  const locale = useLocale();
  const d = discountView(item);

  return (
    <li
      className={cn(
        "flex flex-wrap items-center gap-x-4 gap-y-2 py-3",
        picked && "-mx-2 rounded-lg bg-muted/60 px-2",
      )}
    >
      <div className="min-w-0 flex-1 basis-48">
        <p className="truncate font-medium">{item.name}</p>
        <p className="text-xs text-muted-foreground">
          <Ka>{item.merchant_name}</Ka>
          {item.delivery_days != null && (
            <span className="ml-2 inline-flex items-center gap-1">
              <Truck className="size-3" aria-hidden />
              {item.delivery_days}{" "}
              <T>{item.delivery_days === 1 ? t.compare.day : t.compare.days}</T>
            </span>
          )}
        </p>
      </div>

      <div className="flex items-center gap-2 text-sm">
        {d.claimed && (
          <span
            className={cn(
              "tabular-nums",
              d.tone === "inflated" && "text-muted-foreground line-through",
            )}
          >
            {d.claimed}
          </span>
        )}
        {d.real && d.claimed && (
          <Tooltip>
            <TooltipTrigger asChild>
              <Badge
                variant="outline"
                tabIndex={0}
                className={cn(
                  "gap-1",
                  d.tone === "inflated" ? "text-destructive" : "text-success",
                )}
              >
                {d.tone === "inflated" ? (
                  <ShieldAlert className="size-3" aria-hidden />
                ) : (
                  <ShieldCheck className="size-3" aria-hidden />
                )}
                <T>{t.compare.real}</T> {d.real}
              </Badge>
            </TooltipTrigger>
            <TooltipContent>
              <T>
                {d.tone === "inflated" ? t.compare.inflated : t.compare.honest}
              </T>
              {item.median_30d != null && (
                <>
                  {" · "}
                  <T>{t.compare.median}</T> {formatGel(item.median_30d, locale)}
                </>
              )}
            </TooltipContent>
          </Tooltip>
        )}
      </div>

      <div className="ml-auto flex items-center gap-3">
        <span className="font-semibold tabular-nums">
          {formatGel(item.price, locale)}
        </span>
        <ProductDetails item={item} />
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              size="icon-sm"
              variant="ghost"
              onClick={onResearch}
              aria-label={t.compare.research}
            >
              <ScanSearch aria-hidden />
            </Button>
          </TooltipTrigger>
          <TooltipContent>
            <T>{t.compare.research}</T>
          </TooltipContent>
        </Tooltip>
        {fakeStock ? (
          <Badge variant="destructive" className="gap-1">
            <PackageX className="size-3" aria-hidden />
            <T>{t.compare.fakeStock}</T>
          </Badge>
        ) : picked ? (
          <Badge>
            <T>{t.compare.picked}</T>
          </Badge>
        ) : (
          canBuy && (
            <Button
              size="sm"
              variant="outline"
              onClick={onBuy}
              disabled={buying}
            >
              {buying && <Loader2 className="animate-spin" aria-hidden />}
              <T>{t.compare.buy}</T>
            </Button>
          )
        )}
      </div>
    </li>
  );
}

/** Both merchants side by side: claimed vs real discount. Buy = demo path without the LLM. */
export function ComparisonPanel() {
  const t = useT();
  const [query, setQuery] = useState("");
  const [submitted, setSubmitted] = useState("");
  const compare = useCompare(submitted);
  const mandateId = useUi((s) => s.currentMandateId);
  const mandate = useCurrentMandate().data;
  const current = useCurrentOrder().data;
  const purchase = usePurchase({ silent: true });
  const [fakeStock, setFakeStock] = useState<Set<string>>(new Set());
  const [buyingKey, setBuyingKey] = useState<string | null>(null);
  const [researching, setResearching] = useState<CompareItem | null>(null);

  const signed = mandate?.status === "active";
  // P10: one active payment per mandate. Buying again would only produce a denial.
  const busyOrder = !!current && !isSettled(current.state);
  const canBuy = signed && !busyOrder;
  // a failed or denied order frees its product for another try
  const pickedKey =
    current && current.state !== "PAYMENT_FAILED" && current.state !== "DENIED"
      ? key({
          merchant_id: current.merchant_id,
          product_id: current.checkout.items[0]?.product_id ?? "",
        })
      : null;

  function buy(item: CompareItem) {
    if (!mandateId || purchase.isPending) return; // one purchase at a time (P10)
    const k = key(item);
    setBuyingKey(k);
    purchase.mutate(
      { mandateId, merchantId: item.merchant_id, productId: item.product_id },
      {
        onError: (e) => {
          if (e instanceof ApiError && e.step === "reserve")
            setFakeStock((s) => new Set(s).add(k));
        },
        onSettled: () => setBuyingKey(null),
      },
    );
  }

  const purchaseError =
    purchase.error &&
    !(purchase.error instanceof ApiError && purchase.error.step === "reserve")
      ? purchase.error.message
      : null;

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <T as="h2">{t.compare.title}</T>
        </CardTitle>
        <CardDescription>
          <T>{t.compare.lead}</T>
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <form
          role="search"
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            setSubmitted(query.trim());
          }}
        >
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label={t.compare.search}
            placeholder="Sony, JBL…"
          />
          <Button
            type="submit"
            variant="outline"
            size="icon"
            aria-label={t.compare.search}
          >
            <Search aria-hidden />
          </Button>
        </form>

        {compare.data?.blocked_merchants.map((m) => (
          <Alert key={m} variant="destructive">
            <Ban aria-hidden />
            <AlertDescription>
              {m}: <T>{t.compare.blocked}</T>
            </AlertDescription>
          </Alert>
        ))}
        {Object.keys(compare.data?.errors ?? {}).map((m) => (
          <p key={m} className="text-sm text-muted-foreground">
            {m}: <T>{t.compare.unavailable}</T>
          </p>
        ))}
        {!canBuy && (
          <T as="p" className="text-sm text-muted-foreground">
            {signed ? t.compare.orderInFlight : t.compare.needMandate}
          </T>
        )}
        {purchaseError && (
          <Alert variant="destructive">
            <AlertDescription>
              <Ka>{purchaseError}</Ka>
            </AlertDescription>
          </Alert>
        )}

        {compare.isPending ? (
          <div className="space-y-2">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-12 w-full" />
            ))}
          </div>
        ) : compare.isError ? (
          <Ka as="p" className="text-sm text-destructive">
            {compare.error.message}
          </Ka>
        ) : compare.data.items.length === 0 ? (
          <T as="p" className="text-sm text-muted-foreground">
            {t.compare.empty}
          </T>
        ) : (
          <ul className="divide-y">
            {compare.data.items.map((item) => (
              <Row
                key={key(item)}
                item={item}
                picked={pickedKey === key(item)}
                fakeStock={fakeStock.has(key(item))}
                canBuy={canBuy}
                buying={buyingKey === key(item)}
                onBuy={() => buy(item)}
                onResearch={() => setResearching(item)}
              />
            ))}
          </ul>
        )}
        <ResearchDialog
          item={researching}
          mandateId={mandateId}
          onClose={() => setResearching(null)}
        />
      </CardContent>
    </Card>
  );
}
