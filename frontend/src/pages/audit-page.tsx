import { PageHeader } from "@/components/page-header";
import { S } from "@/lib/strings";

export function AuditPage() {
  return (
    <section aria-labelledby="audit-title">
      <PageHeader
        id="audit-title"
        title={S.pages.auditTitle}
        lead={S.pages.auditLead}
      />
    </section>
  );
}
