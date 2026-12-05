import { useHealth, useProductResearch } from "@/api/hooks";
import type { CompareItem } from "@/api/schemas";
import { Ka } from "@/components/ka";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { ResearchCard } from "@/features/chat/research-card";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

/** One comparison row researched across every shop, the same way the agent does it (AI-83). */
export function ResearchDialog({
  item,
  mandateId,
  onClose,
}: {
  item: CompareItem | null;
  mandateId: string | null;
  onClose: () => void;
}) {
  const t = useT();
  const health = useHealth();
  const research = useProductResearch(
    item ? { merchantId: item.merchant_id, productId: item.product_id } : null,
    mandateId,
  );
  // "ask the agent" sends a chat message: only when an LLM is configured
  const agentOn = !!health.data && health.data.llm !== "mock";

  return (
    <Dialog open={!!item} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[85dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>
            <T>{t.compare.researchTitle}</T>
          </DialogTitle>
          <DialogDescription>
            {item && <span className="font-medium">{item.name}</span>}{" "}
            <T>{t.compare.researchLead}</T>
          </DialogDescription>
        </DialogHeader>
        {research.isPending ? (
          <div className="space-y-2" aria-busy="true">
            <Skeleton className="h-4 w-48" />
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        ) : research.isError ? (
          <Ka as="p" role="alert" className="text-sm text-destructive">
            {research.error.message}
          </Ka>
        ) : (
          <ResearchCard e={research.data} ask={agentOn} showOthers />
        )}
      </DialogContent>
    </Dialog>
  );
}
