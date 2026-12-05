import { Languages } from "lucide-react";

import { Button } from "@/components/ui/button";
import { useLocaleStore, useT } from "@/i18n";

/** Georgian <-> English. The label is written in the language it switches to. */
export function LanguageSwitch({ className }: { className?: string }) {
  const t = useT();
  const { locale, setLocale } = useLocaleStore();
  const next = locale === "ka" ? "en" : "ka";
  return (
    <Button
      variant="ghost"
      size="sm"
      className={className}
      onClick={() => setLocale(next)}
      aria-label={t.lang.switchLabel}
    >
      <Languages aria-hidden />
      <span lang={next}>{t.lang.switchTo}</span>
    </Button>
  );
}
