import { PageHeader } from "@/components/page-header";
import { S } from "@/lib/strings";

export function HomePage() {
  return (
    <section aria-labelledby="home-title">
      <PageHeader
        id="home-title"
        title={S.pages.agentTitle}
        lead={S.pages.agentLead}
      />
    </section>
  );
}
