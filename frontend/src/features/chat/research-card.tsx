import { ArrowRightLeft, MapPin, Search, ShoppingCart } from "lucide-react";

import { useChat } from "@/api/hooks";
import type { ProductResearchEvent, ResearchOffer } from "@/api/schemas";
import { Ka } from "@/components/ka";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useLocale, useT } from "@/i18n";
import { T } from "@/i18n/t";

function OfferLine({ o }: { o: ResearchOffer }) {
  const t = useT();
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Ka className="font-medium">{o.name}</Ka>
      <span aria-hidden>·</span>
      <Ka>{o.merchant_name}</Ka>
      <Badge variant={o.local ? "secondary" : "outline"} className="gap-1">
        <MapPin className="size-3" aria-hidden />
        <T>{o.local ? t.chat.research.local : t.chat.research.abroad}</T>
      </Badge>
      <span className="font-mono tabular-nums">
        {o.effective_price.toFixed(2)} ₾
      </span>
      {o.cashback_amount > 0 && (
        <span className="text-muted-foreground">
          <T>{t.chat.research.cashback}</T> {o.cashback_amount.toFixed(2)} ₾
        </span>
      )}
    </div>
  );
}

/** The agent researched the chosen product at every shop (local shops first, then the cheapest). */
export function ResearchCard({ e }: { e: ProductResearchEvent }) {
  const t = useT();
  const locale = useLocale();
  const chat = useChat();
  const best = e.verdict === "switch_recommended" ? e.best : null;

  const ask = () => {
    if (!best) return;
    const msg =
      locale === "en"
        ? `Buy ${best.name} from ${best.merchant_name} instead`
        : `იყიდე ${best.name} ${best.merchant_name}-დან`;
    chat.mutate(msg);
  };

  return (
    <div className="space-y-2 rounded-md border bg-muted/40 p-2.5 text-xs">
      <p className="flex items-center gap-2 font-medium">
        {best ? (
          <ArrowRightLeft className="size-3.5" aria-hidden />
        ) : (
          <Search className="size-3.5" aria-hidden />
        )}
        <T>{best ? t.chat.research.better : t.chat.research.keep}</T>
      </p>
      <div className="space-y-1">
        <T as="p" className="text-muted-foreground">
          {t.chat.research.chosen}
        </T>
        <OfferLine o={e.chosen} />
      </div>
      {best && (
        <div className="space-y-1">
          <T as="p" className="text-muted-foreground">
            {best.match === "same"
              ? t.chat.research.sameModel
              : t.chat.research.similar}
          </T>
          <OfferLine o={best} />
        </div>
      )}
      {e.reasons_ka.length > 0 && (
        <ul className="list-disc space-y-0.5 ps-4">
          {e.reasons_ka.map((r, i) => (
            <li key={i}>
              <Ka>{r}</Ka>
            </li>
          ))}
        </ul>
      )}
      {best && (
        <Button
          size="sm"
          variant="outline"
          onClick={ask}
          disabled={chat.isPending}
        >
          <ShoppingCart aria-hidden />
          <T>{t.chat.research.buyInstead}</T>
        </Button>
      )}
    </div>
  );
}
