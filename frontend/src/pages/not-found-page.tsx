import { Link } from "react-router";

import { Ka } from "@/components/ka";
import { Button } from "@/components/ui/button";
import { S } from "@/lib/strings";

export function NotFoundPage() {
  return (
    <section className="space-y-4 py-16 text-center">
      <Ka as="h1" className="text-2xl font-semibold">
        {S.pages.notFound}
      </Ka>
      <Button asChild variant="outline">
        <Link to="/">
          <Ka>{S.pages.home}</Ka>
        </Link>
      </Button>
    </section>
  );
}
