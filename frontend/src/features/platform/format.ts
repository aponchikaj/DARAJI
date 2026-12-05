// Formatting helpers bound to the current UI language.
import { useLocale } from "@/i18n";
import { formatDay, formatGel } from "@/lib/format";

export function useFmt() {
  const locale = useLocale();
  return {
    locale,
    gel: (n: number) => formatGel(n, locale),
    day: (iso: string | null | undefined) =>
      iso ? formatDay(iso, locale) : "—",
  };
}

/** Text-field limit message: "At most {n} characters". */
export function maxMsg(template: string, n: number): string {
  return template.replace("{n}", String(n));
}

/** aria props tying a control to its inline error (ids follow Field: `${id}-error`). */
export const describe = (id: string, err?: unknown) => ({
  id,
  "aria-invalid": err ? true : undefined,
  "aria-describedby": err ? `${id}-error` : undefined,
});
