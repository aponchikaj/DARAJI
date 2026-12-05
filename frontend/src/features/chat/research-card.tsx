import { ArrowRightLeft, MapPin, Search, ShoppingCart } from "lucide-react";

import { useChat, useChatBusy } from "@/api/hooks";
import type {
  ProductResearch,
  ProductResearchEvent,
  ResearchOffer,
} from "@/api/schemas";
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

/** What both the chat event and GET /api/products/research carry. */
export type ResearchResult = Pick<
  ProductResearchEvent | ProductResearch,
  "verdict" | "chosen" | "best" | "reasons_ka"
> & { alternatives?: ResearchOffer[] };

const offerKey = (o: ResearchOffer) => `${o.merchant_id}/${o.product_id}`;

/**
 * The agent researched the chosen product at every shop (local shops first, then the cheapest).
 * ask: show "ask the agent to buy this instead" (sends a chat message). showOthers: list the
 * remaining alternatives too (the comparison dialog; the chat bubble stays short).
 */
export function ResearchCard({
  e,
  ask: showAsk = true,
  showOthers = false,
}: {
  e: ResearchResult;
  ask?: boolean;
  showOthers?: boolean;
}) {
  const t = useT();
  const locale = useLocale();
  const chat = useChat();
  // any running turn of this chat (the panel's own send included): a second message would only get "busy"
  const chatBusy = useChatBusy();
  const best = e.verdict === "switch_recommended" ? e.best : null;
  const others = showOthers
    ? (e.alternatives ?? []).filter(
        (o) =>
          offerKey(o) !== offerKey(e.chosen) &&
          (!best || offerKey(o) !== offerKey(best)),
      )
    : [];

  const ask = () => {
    if (!best || chatBusy) return;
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
      {others.length > 0 && (
        <div className="space-y-1">
          <T as="p" className="text-muted-foreground">
            {t.chat.research.others}
          </T>
          <ul className="space-y-1">
            {others.map((o) => (
              <li key={offerKey(o)}>
                <OfferLine o={o} />
              </li>
            ))}
          </ul>
        </div>
      )}
      {best && showAsk && (
        <Button size="sm" variant="outline" onClick={ask} disabled={chatBusy}>
          <ShoppingCart aria-hidden />
          <T>{t.chat.research.buyInstead}</T>
        </Button>
      )}
    </div>
  );
}
