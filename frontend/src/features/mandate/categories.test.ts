// GET /api/categories: the Zod boundary, the fallback list and sync with the backend's fixed label map.
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { CategoryList } from "@/api/schemas";
import { en } from "@/i18n/en";
import { ka } from "@/i18n/ka";

import { FALLBACK_CATEGORIES } from "./categories";

const py = readFileSync(
  path.resolve(
    __dirname,
    "../../../../backend/src/daraji_backend/merchants/categories.py",
  ),
  "utf8",
);
/** id -> [ka, en] from CATEGORY_LABELS in merchants/categories.py. */
const backendLabels = Object.fromEntries(
  [...py.matchAll(/^\s+"([a-z_]+)": \("([^"]+)", "([^"]+)"\),$/gm)].map((m) => [
    m[1],
    [m[2], m[3]],
  ]),
);

const response = [
  { id: "accessories", label_ka: "აქსესუარები", label_en: "Accessories" },
  { id: "headphones", label_ka: "ყურსასმენები", label_en: "Headphones" },
  { id: "laptops", label_ka: "ლეპტოპები", label_en: "Laptops" },
  { id: "phones", label_ka: "მობილური ტელეფონები", label_en: "Phones" },
];

describe("CategoryList schema", () => {
  it("accepts the backend shape", () => {
    expect(CategoryList.parse(response)).toEqual(response);
  });

  it("rejects ids that are not plain snake_case words", () => {
    for (const id of ["Laptops", "lap tops", "", "<script>", "a".repeat(40)]) {
      expect(CategoryList.safeParse([{ ...response[0], id }]).success, id).toBe(
        false,
      );
    }
  });

  it("rejects a missing label", () => {
    expect(
      CategoryList.safeParse([{ id: "tv", label_ka: "ტელევიზორები" }]).success,
    ).toBe(false);
  });

  it("clips a runaway label", () => {
    const [c] = CategoryList.parse([
      { ...response[0], label_en: "x".repeat(500) },
    ]);
    expect(c.label_en.length).toBeLessThanOrEqual(200);
  });
});

describe("category labels", () => {
  it("falls back to the original two categories", () => {
    expect(FALLBACK_CATEGORIES.map((c) => c.id)).toEqual([
      "headphones",
      "accessories",
    ]);
    expect(CategoryList.safeParse(FALLBACK_CATEGORIES).success).toBe(true);
  });

  it("the backend map, the fallback and both dictionaries agree", () => {
    const ids = Object.keys(backendLabels);
    expect(ids).toContain("laptops");
    expect(ids.length).toBeGreaterThanOrEqual(10);
    for (const id of ids) {
      const [kaLabel, enLabel] = backendLabels[id];
      expect(ka.category[id], id).toBe(kaLabel);
      expect((en.category as Record<string, string>)[id], id).toBe(enLabel);
    }
    for (const c of FALLBACK_CATEGORIES) {
      expect([c.label_ka, c.label_en]).toEqual(backendLabels[c.id]);
    }
  });
});
