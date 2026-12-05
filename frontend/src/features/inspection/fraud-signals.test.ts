import { describe, expect, it } from "vitest";

import { en } from "@/i18n/en";
import { ka } from "@/i18n/ka";

import { signalLabel } from "./signal-label";

describe("signalLabel", () => {
  it("labels the Wave 4 signals by the prefix before ':'", () => {
    expect(signalLabel("phash_duplicate:ORD-1002", en.fraudSignal)).toBe(
      `${en.fraudSignal.phash_duplicate} (ORD-1002)`,
    );
    expect(signalLabel("catalog_photo_reuse:A-101", ka.fraudSignal)).toBe(
      `${ka.fraudSignal.catalog_photo_reuse} (A-101)`,
    );
    expect(signalLabel("photo_text_instruction", en.fraudSignal)).toBe(
      en.fraudSignal.photo_text_instruction,
    );
  });

  it("keeps unknown signals visible as raw codes", () =>
    expect(signalLabel("new_signal:x", en.fraudSignal)).toBe("new_signal (x)"));
});
