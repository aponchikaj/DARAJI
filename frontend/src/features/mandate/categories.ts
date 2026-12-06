// Mandate categories: GET /api/categories (the shops' catalogs), with the original two as a fallback while the
// list loads or when the request fails. Labels come from the API (fixed backend map), then the i18n dict.
import { useCategories } from "@/api/hooks";
import type { Category } from "@/api/schemas";
import { useLocale, useT } from "@/i18n";

export const FALLBACK_CATEGORIES: readonly Category[] = [
  { id: "headphones", label_ka: "ყურსასმენები", label_en: "Headphones" },
  { id: "accessories", label_ka: "აქსესუარები", label_en: "Accessories" },
];

/** The categories to offer (API list, else the fallback) and a label for any id in the UI language. */
export function useCategoryOptions() {
  const t = useT();
  const locale = useLocale();
  const q = useCategories();
  const options = q.data?.length ? q.data : FALLBACK_CATEGORIES;
  const byId = new Map(options.map((c) => [c.id, c]));
  const label = (id: string) => {
    const c = byId.get(id);
    if (c) return locale === "en" ? c.label_en : c.label_ka;
    return t.category[id] ?? id;
  };
  return { options, label, loading: q.isPending };
}
