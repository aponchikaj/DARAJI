import { PageHeader } from "@/components/page-header";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

export function AboutPage() {
  const a = useT().platform.about;
  return (
    <section aria-labelledby="about-title" className="space-y-6">
      <PageHeader id="about-title" title={a.title} lead={a.lead} />
      <section className="space-y-2">
        <T as="h2" className="text-lg font-semibold">
          {a.missionTitle}
        </T>
        <T as="p">{a.mission}</T>
      </section>
      <section className="space-y-2">
        <T as="h2" className="text-lg font-semibold">
          {a.teamTitle}
        </T>
        <ul className="space-y-1">
          {a.team.map((m) => (
            <li key={m.name}>
              <T className="font-medium">{m.name}</T>: <T>{m.role}</T>
            </li>
          ))}
        </ul>
      </section>
    </section>
  );
}
