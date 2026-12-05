// AI-25 preference memory: display helpers (keys and value shapes from backend agent/memory.py KEYS).
import type { Locale } from "@/i18n";
import { formatGel } from "@/lib/format";

/** One stored value as text: budget in GEL, lists joined, anything else as JSON. */
export function formatPrefValue(
  key: string,
  value: unknown,
  locale: Locale = "ka",
): string {
  if (key === "budget_default" && typeof value === "number")
    return formatGel(value, locale);
  if (Array.isArray(value)) return value.map(String).join(", ");
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean")
    return String(value);
  return JSON.stringify(value) ?? "";
}

/** Known label for a key, else the raw key (a key the UI does not know yet stays visible). */
export const prefLabel = (key: string, labels: Record<string, string>) =>
  labels[key] ?? key;
