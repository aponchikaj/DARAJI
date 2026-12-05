import { PageHeader } from "@/components/page-header";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

export function BuyerProtectionPage() {
  const p = useT().platform.protection;
  return (
    <section aria-labelledby="protection-title" className="space-y-6">
      <PageHeader id="protection-title" title={p.title} lead={p.lead} />
      <section className="space-y-2">
        <T as="h2" className="text-lg font-semibold">
          {p.stepsTitle}
        </T>
        <ol className="list-decimal space-y-1 pl-5">
          {p.steps.map((s) => (
            <li key={s}>
              <T>{s}</T>
            </li>
          ))}
        </ol>
      </section>
      <section className="space-y-2">
        <T as="h2" className="text-lg font-semibold">
          {p.timersTitle}
        </T>
        <ul className="list-disc space-y-1 pl-5">
          {p.timers.map((s) => (
            <li key={s}>
              <T>{s}</T>
            </li>
          ))}
        </ul>
      </section>
      <section className="space-y-2">
        <T as="h2" className="text-lg font-semibold">
          {p.disputeTitle}
        </T>
        <T as="p">{p.disputeBody}</T>
      </section>
      <section className="space-y-2">
        <T as="h2" className="text-lg font-semibold">
          {p.rulesTitle}
        </T>
        <T as="p">{p.rulesLead}</T>
        <ul className="list-disc space-y-1 pl-5">
          {p.rules.map((s) => (
            <li key={s}>
              <T>{s}</T>
            </li>
          ))}
        </ul>
      </section>
    </section>
  );
}
