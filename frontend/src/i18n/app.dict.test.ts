import { describe, expect, it } from "vitest";

import {
  DISPUTE_REASONS,
  DISPUTE_STATUSES,
  NOTIFICATION_KINDS,
  ROLES,
  TICKET_CATEGORIES,
  TICKET_STATUSES,
} from "@/api/me.schemas";
import { hasGeorgian } from "@/lib/ka";

import { appEn } from "./app.en";
import { appKa } from "./app.ka";
import { en } from "./en";
import { dictionaries } from "./index";
import { ka } from "./ka";

function keys(o: object, prefix = ""): string[] {
  return Object.entries(o).flatMap(([k, v]) =>
    v && typeof v === "object" ? keys(v, `${prefix}${k}.`) : [`${prefix}${k}`],
  );
}

describe("platform strings (app.ka.ts / app.en.ts)", () => {
  it("en and ka have the same keys", () =>
    expect(keys(appEn).sort()).toEqual(keys(appKa).sort()));

  it("do not overwrite a core key", () => {
    for (const k of Object.keys(appKa)) {
      expect(k in ka, k).toBe(false);
      expect(k in en, k).toBe(false);
    }
  });

  it("are merged into both dictionaries", () => {
    expect(dictionaries.ka.platform).toBe(appKa.platform);
    expect(dictionaries.en.platform).toBe(appEn.platform);
    expect(dictionaries.ka.state.HELD).toBe(ka.state.HELD);
  });

  it("name every enum value the API returns", () => {
    for (const d of [appKa, appEn]) {
      const p = d.platform;
      expect(Object.keys(p.notifications.kind)).toEqual([
        ...NOTIFICATION_KINDS,
      ]);
      expect(Object.keys(p.disputes.reason)).toEqual([...DISPUTE_REASONS]);
      expect(Object.keys(p.disputes.status)).toEqual([...DISPUTE_STATUSES]);
      expect(Object.keys(p.support.category)).toEqual([...TICKET_CATEGORIES]);
      expect(Object.keys(p.support.status)).toEqual([...TICKET_STATUSES]);
      expect(Object.keys(p.admin.role)).toEqual([...ROLES]);
      expect(p.protection.rules).toHaveLength(10);
    }
  });

  it("ka is Mkhedruli, no Mtavruli capitals", () => {
    const all = JSON.stringify(appKa);
    expect(hasGeorgian(all)).toBe(true);
    expect(/[Ა-Ჿ]/.test(all)).toBe(false);
  });

  it("en has no Georgian", () =>
    expect(hasGeorgian(JSON.stringify(appEn))).toBe(false));
});
