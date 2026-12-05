// UI language: Georgian (default) or English. The choice is remembered per browser.
// Backend text (reasons_ka, findings_ka, error messages) exists only in Georgian: render it with <Ka>.
import { useEffect } from "react";
import { create } from "zustand";

import { en } from "./en";
import { ka, type Dict } from "./ka";

export type Locale = "ka" | "en";
export type { Dict };

export const dictionaries: Record<Locale, Dict> = { ka, en };

const KEY = "daraji.locale";

function readLocale(): Locale {
  try {
    return localStorage.getItem(KEY) === "en" ? "en" : "ka";
  } catch {
    return "ka";
  }
}

type LocaleState = { locale: Locale; setLocale: (l: Locale) => void };

export const useLocaleStore = create<LocaleState>()((set) => ({
  locale: readLocale(),
  setLocale: (locale) => {
    try {
      localStorage.setItem(KEY, locale);
    } catch {
      // private mode: the choice lasts for this tab only
    }
    set({ locale });
  },
}));

export const useLocale = () => useLocaleStore((s) => s.locale);

/** Strings for the current UI language. */
export function useT(): Dict {
  return dictionaries[useLocale()];
}

/** Keeps <html lang> in sync so screen readers and the :lang(ka) font rule follow the switch. */
export function useHtmlLang() {
  const locale = useLocale();
  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);
}
