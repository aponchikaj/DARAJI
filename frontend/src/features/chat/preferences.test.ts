import { describe, expect, it } from "vitest";

import { PreferenceDeleted, Preferences } from "@/api/schemas";

import { formatPrefValue, prefLabel } from "./preferences";

describe("preferences (AI-25)", () => {
  it("parses GET /api/preferences/{session}", () => {
    const p = Preferences.parse({
      session_id: "web-1",
      preferences: {
        budget_default: 300,
        preferred_colors: ["შავი", "თეთრი"],
        delivery_city: "თბილისი",
      },
    });
    expect(Object.keys(p.preferences)).toHaveLength(3);
  });

  it("parses the DELETE result", () =>
    expect(
      PreferenceDeleted.parse({
        session_id: "web-1",
        key: "language",
        deleted: true,
      }).deleted,
    ).toBe(true));

  it("formats values by shape", () => {
    expect(formatPrefValue("budget_default", 300, "en")).toBe("300.00 ₾");
    expect(formatPrefValue("preferred_colors", ["შავი", "თეთრი"])).toBe(
      "შავი, თეთრი",
    );
    expect(formatPrefValue("language", "en")).toBe("en");
    expect(formatPrefValue("x", { a: 1 })).toBe('{"a":1}');
  });

  it("labels known keys and keeps unknown keys raw", () => {
    expect(prefLabel("language", { language: "Language" })).toBe("Language");
    expect(prefLabel("new_key", {})).toBe("new_key");
  });
});
