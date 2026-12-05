import { Brain, Loader2, Trash2 } from "lucide-react";

import { useDeletePreference, usePreferences } from "@/api/hooks";
import { Button } from "@/components/ui/button";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { useLocale, useT } from "@/i18n";
import { T } from "@/i18n/t";

import { formatPrefValue, prefLabel } from "./preferences";

/** "What the agent remembers": stored preferences of this chat, each one deletable. */
export function PreferencesPopover({ sessionId }: { sessionId: string }) {
  const t = useT();
  const locale = useLocale();
  const prefs = usePreferences(sessionId);
  const del = useDeletePreference(sessionId);
  const entries = Object.entries(prefs.data?.preferences ?? {});

  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="sm" aria-label={t.chat.memory.title}>
          <Brain aria-hidden />
          {entries.length > 0 && (
            <span className="tabular-nums">{entries.length}</span>
          )}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-72 space-y-2 p-3 text-sm">
        <T as="p" className="font-medium">
          {t.chat.memory.title}
        </T>
        {prefs.isPending ? (
          <Loader2 className="size-4 animate-spin" aria-hidden />
        ) : prefs.isError ? (
          <T as="p" className="text-xs text-muted-foreground">
            {t.chat.memory.unavailable}
          </T>
        ) : entries.length === 0 ? (
          <T as="p" className="text-xs text-muted-foreground">
            {t.chat.memory.empty}
          </T>
        ) : (
          <ul className="space-y-1">
            {entries.map(([key, value]) => (
              <li key={key} className="flex items-center gap-2">
                <div className="min-w-0 flex-1">
                  <T as="p" className="text-xs text-muted-foreground">
                    {prefLabel(key, t.chat.memory.keys)}
                  </T>
                  <p lang="ka" className="truncate">
                    {formatPrefValue(key, value, locale)}
                  </p>
                </div>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label={`${t.chat.memory.forget}: ${prefLabel(key, t.chat.memory.keys)}`}
                  disabled={del.isPending}
                  onClick={() => del.mutate(key)}
                >
                  {del.isPending && del.variables === key ? (
                    <Loader2 className="animate-spin" aria-hidden />
                  ) : (
                    <Trash2 aria-hidden />
                  )}
                </Button>
              </li>
            ))}
          </ul>
        )}
        <T as="p" className="text-[11px] text-muted-foreground">
          {t.chat.memory.note}
        </T>
      </PopoverContent>
    </Popover>
  );
}
