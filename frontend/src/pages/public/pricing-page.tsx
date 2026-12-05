import { PageHeader } from "@/components/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

export function PricingPage() {
  const p = useT().platform.pricing;
  return (
    <section aria-labelledby="pricing-title" className="space-y-6">
      <PageHeader id="pricing-title" title={p.title} lead={p.lead} />
      <Card>
        <CardHeader>
          <CardTitle>
            <T as="h2">{p.freeTitle}</T>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <T as="p">{p.freeBody}</T>
        </CardContent>
      </Card>
      <section className="space-y-2">
        <T as="h2" className="text-lg font-semibold">
          {p.limitsTitle}
        </T>
        <ul className="list-disc space-y-1 pl-5">
          {p.limits.map((l) => (
            <li key={l}>
              <T>{l}</T>
            </li>
          ))}
        </ul>
      </section>
      <section className="space-y-2">
        <T as="h2" className="text-lg font-semibold">
          {p.demoTitle}
        </T>
        <T as="p">{p.demoBody}</T>
      </section>
    </section>
  );
}
