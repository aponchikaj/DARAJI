import { T } from "@/i18n/t";

/** Page title + one-line lead in the current UI language. */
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
      <T as="h1" id={id} className="text-2xl font-semibold tracking-tight">
        {title}
      </T>
      <T as="p" className="text-muted-foreground">
        {lead}
      </T>
    </div>
  );
}
