import { PageHeader } from "@/components/page-header";
import { S } from "@/lib/strings";

export function ReviewPage() {
  return (
    <section aria-labelledby="review-title">
      <PageHeader
        id="review-title"
        title={S.pages.reviewTitle}
        lead={S.pages.reviewLead}
      />
    </section>
  );
}
