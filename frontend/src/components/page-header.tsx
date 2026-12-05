import { Ka } from "@/components/ka";

/** Page title + one-line lead, both Georgian. */
export function PageHeader({
  id,
  title,
  lead,
}: {
  id: string;
  title: string;
  lead: string;
}) {
  return (
    <div className="mb-6 space-y-1">
      <Ka as="h1" id={id} className="text-2xl font-semibold tracking-tight">
        {title}
      </Ka>
      <Ka as="p" className="text-muted-foreground">
        {lead}
      </Ka>
    </div>
  );
}
