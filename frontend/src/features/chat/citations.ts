// KB citations in agent replies (AI-35): the agent cites knowledge-base chunks as [kb:<id>].
import type { ChatEvent, KbSource } from "@/api/schemas";

export type Segment =
  { type: "text"; text: string } | { type: "cite"; id: string };

// [kb:faq-1] and [kb:faq-1, kb:faq-2]
const CITE = /\[kb:([^\]\n]+)\]/g;

/** Split reply text into plain text and citation markers, in order. Empty text pieces are dropped. */
export function splitCitations(text: string): Segment[] {
  const out: Segment[] = [];
  let last = 0;
  for (const m of text.matchAll(CITE)) {
    const at = m.index ?? 0;
    if (at > last) out.push({ type: "text", text: text.slice(last, at) });
    for (const raw of m[1].split(/,\s*/)) {
      const id = raw.replace(/^kb:/, "").trim();
      if (id) out.push({ type: "cite", id });
    }
    last = at + m[0].length;
  }
  if (last < text.length) out.push({ type: "text", text: text.slice(last) });
  return out;
}

/**
 * Sources for one reply: chunks/ids from kb_sources events first, then ids cited in the text but not
 * announced (still listed, so every chip has a line to jump to). Unique by id, in first-seen order.
 */
export function collectSources(events: ChatEvent[], text: string): KbSource[] {
  const byId = new Map<string, KbSource>();
  for (const e of events) {
    if (e.type !== "kb_sources") continue;
    const chunks = Array.isArray(e.chunks) ? (e.chunks as KbSource[]) : [];
    for (const c of chunks) if (!byId.has(c.id)) byId.set(c.id, c);
    const ids = Array.isArray(e.ids) ? (e.ids as string[]) : [];
    for (const id of ids) if (!byId.has(id)) byId.set(id, { id });
  }
  for (const s of splitCitations(text))
    if (s.type === "cite" && !byId.has(s.id)) byId.set(s.id, { id: s.id });
  return [...byId.values()];
}
