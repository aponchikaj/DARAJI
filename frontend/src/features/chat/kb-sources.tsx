import { BookOpen } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import type { KbSource } from "@/api/schemas";
import { Badge } from "@/components/ui/badge";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";
import { cn } from "@/lib/utils";

import { splitCitations } from "./citations";

const sourceName = (s: KbSource) => s.title || s.id;

/** Reply text with [kb:<id>] markers shown as numbered chips; a chip jumps to its source line. */
export function CitedText({
  text,
  sources,
  onCite,
}: {
  text: string;
  sources: KbSource[];
  onCite: (id: string) => void;
}) {
  const t = useT();
  return (
    <>
      {splitCitations(text).map((seg, i) => {
        if (seg.type === "text") return <span key={i}>{seg.text}</span>;
        const n = sources.findIndex((s) => s.id === seg.id) + 1;
        const src = sources[n - 1];
        return (
          <button
            key={i}
            type="button"
            onClick={() => onCite(seg.id)}
            title={src ? sourceName(src) : seg.id}
            aria-label={`${t.chat.kb.source} ${n || seg.id}`}
            className="mx-0.5 inline-flex h-4 min-w-4 items-center justify-center rounded-sm bg-primary/10 px-1 align-text-top font-mono text-[10px] font-medium text-primary hover:bg-primary/20 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            {n || "?"}
          </button>
        );
      })}
    </>
  );
}

/** Compact "Sources" list under a reply; `highlight` flashes the line a chip pointed at. */
export function SourcesList({
  sources,
  highlight,
}: {
  sources: KbSource[];
  highlight: { id: string; n: number } | null;
}) {
  const t = useT();
  const refs = useRef(new Map<string, HTMLLIElement>());
  const [faded, setFaded] = useState(0); // click counter whose flash has ended
  const flash = highlight && highlight.n !== faded ? highlight.id : null;

  useEffect(() => {
    if (!highlight) return;
    const el = refs.current.get(highlight.id);
    const reduce = window.matchMedia?.(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    el?.scrollIntoView({
      block: "nearest",
      behavior: reduce ? "auto" : "smooth",
    });
    el?.focus({ preventScroll: true });
    const timer = window.setTimeout(() => setFaded(highlight.n), 1600);
    return () => window.clearTimeout(timer);
  }, [highlight]);

  if (!sources.length) return null;
  return (
    <div className="rounded-md border px-2 py-1.5 text-left text-xs">
      <p className="mb-1 flex items-center gap-1 font-medium text-muted-foreground">
        <BookOpen className="size-3.5" aria-hidden />
        <T>{t.chat.kb.sources}</T>
      </p>
      <ol className="space-y-0.5">
        {sources.map((s, i) => (
          <li
            key={s.id}
            tabIndex={-1}
            ref={(el) => {
              if (el) refs.current.set(s.id, el);
              else refs.current.delete(s.id);
            }}
            className={cn(
              "flex items-center gap-1.5 rounded-sm px-1 py-0.5 outline-none motion-safe:transition-colors",
              flash === s.id && "bg-primary/15",
            )}
          >
            <span className="font-mono text-muted-foreground tabular-nums">
              {i + 1}.
            </span>
            <span lang="ka" className="min-w-0 truncate">
              {sourceName(s)}
            </span>
            {s.title && (
              <span className="font-mono text-[10px] text-muted-foreground">
                {s.id}
              </span>
            )}
            {s.verified === false && (
              <Badge variant="outline" className="h-4 px-1 text-[10px]">
                <T>{t.chat.kb.unverified}</T>
              </Badge>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
