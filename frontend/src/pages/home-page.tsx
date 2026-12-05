import { PageHeader } from "@/components/page-header";
import { MandateCard } from "@/features/mandate/mandate-card";
import { MandateForm } from "@/features/mandate/mandate-form";
import { useT } from "@/i18n";
import { useUi } from "@/store/ui";

export function HomePage() {
  const t = useT();
  const mandateId = useUi((s) => s.currentMandateId);
  const setMandate = useUi((s) => s.setMandate);

  return (
    <section aria-labelledby="home-title">
      <PageHeader
        id="home-title"
        title={t.pages.agentTitle}
        lead={t.pages.agentLead}
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,24rem)]">
        <div className="min-w-0">
          {mandateId ? (
            <MandateCard mandateId={mandateId} onNew={() => setMandate(null)} />
          ) : (
            <MandateForm />
          )}
        </div>
      </div>
    </section>
  );
}
