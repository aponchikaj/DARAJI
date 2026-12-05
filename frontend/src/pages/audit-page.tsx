import { PageHeader } from "@/components/page-header";
import { useT } from "@/i18n";

export function AuditPage() {
  const t = useT();
  return (
    <section aria-labelledby="audit-title">
      <PageHeader
        id="audit-title"
        title={t.pages.auditTitle}
        lead={t.pages.auditLead}
      />
    </section>
  );
}
