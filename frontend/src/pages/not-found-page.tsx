import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { T, useT } from "@/i18n";

export function NotFoundPage() {
  const t = useT();
  return (
    <section className="space-y-4 py-16 text-center">
      <T as="h1" className="text-2xl font-semibold">
        {t.pages.notFound}
      </T>
      <Button asChild variant="outline">
        <Link to="/">
          <T>{t.pages.home}</T>
        </Link>
      </Button>
    </section>
  );
}
