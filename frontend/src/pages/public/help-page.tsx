import { Link } from "react-router";

import { PageHeader } from "@/components/page-header";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

export function HelpPage() {
  const t = useT();
  const h = t.platform.help;
  return (
    <section aria-labelledby="help-title" className="space-y-6">
      <PageHeader id="help-title" title={h.title} lead={h.lead} />
      <div className="space-y-2">
        {h.faq.map((f) => (
          <details key={f.q} className="rounded-md border p-3">
            <summary className="cursor-pointer font-medium">
              <T>{f.q}</T>
            </summary>
            <T as="p" className="pt-2">
              {f.a}
            </T>
          </details>
        ))}
      </div>
      <section className="space-y-1">
        <T as="h2" className="text-lg font-semibold">
          {h.moreTitle}
        </T>
        <p>
          <Link to="/contact" className="underline">
            <T>{h.moreBody}</T>
          </Link>
        </p>
      </section>
    </section>
  );
}
