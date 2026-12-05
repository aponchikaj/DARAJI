// Which model answers the shopping agent right now, from GET /api/health llm_status (AI-69).
import type { Health } from "@/api/schemas";

export type ChipState = "primary" | "backup" | "off";

export function chipState(h: Health): ChipState {
  if (h.llm === "mock" || h.llm_status === null) return "off";
  const s = h.llm_status;
  if (s?.primary === null) return "off";
  if (s?.backup && (s.breaker_open || s.last_provider === s.backup))
    return "backup";
  return "primary";
}

/** "gemini" -> "Gemini"; provider ids are lowercase on the backend. */
export function providerName(id: string | null | undefined): string {
  if (!id) return "LLM";
  return id.charAt(0).toUpperCase() + id.slice(1);
}
