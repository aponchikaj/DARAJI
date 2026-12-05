import { PageHeader } from "@/components/page-header";
import { useT } from "@/i18n";

export function ReviewPage() {
  const t = useT();
  return (
    <section aria-labelledby="review-title">
      <PageHeader
        id="review-title"
        title={t.pages.reviewTitle}
        lead={t.pages.reviewLead}
      />
    </section>
  );
}
