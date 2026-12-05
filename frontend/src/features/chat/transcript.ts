// Chat transcript kept in the browser (the backend keeps the LLM history, not a UI transcript).
import type {
  AgentStep,
  ChatEvent,
  ChatHistory,
  ChatReply,
  ErrorKind,
  StepsPage,
} from "@/api/schemas";

export type Turn = {
  id: string;
  role: "user" | "agent";
  text: string;
  events: ChatEvent[];
  steps: AgentStep[];
  error?: boolean;
  errorKind?: ErrorKind | null;
  retryable?: boolean | null;
  provider?: string | null;
};

const id = () => crypto.randomUUID();

export const addUser = (turns: Turn[], text: string): Turn[] => [
  ...turns,
  { id: id(), role: "user", text, events: [], steps: [] },
];

export const addAgent = (turns: Turn[], r: ChatReply): Turn[] => [
  ...turns,
  {
    id: id(),
    role: "agent",
    text: r.reply,
    events: r.events,
    steps: r.steps ?? [],
    error: r.error,
    errorKind: r.error_kind,
    retryable: r.retryable,
    provider: r.provider,
  },
];

/**
 * Hydrate from the server transcript (AI-68) when the local one is empty (a page reload in a new
 * browser, or local storage cleared), or append the reply to a message sent just before a reload.
 * A local transcript is never overwritten (it may be longer, or carry steps and provider badges the
 * server does not keep).
 */
export function mergeHistory(local: Turn[], server: ChatHistory): Turn[] {
  if (server.turns.length === 0) return local;
  if (local.length === 0) return server.turns.map(fromServer);
  // reloaded while a turn ran: the local transcript ends with the user's message and no reply; the
  // server's ends with that message and the agent's answer -> append just the answer
  const last = local.at(-1)!;
  const [asked, answer] = server.turns.slice(-2);
  if (
    last.role === "user" &&
    asked?.role === "user" &&
    answer?.role === "agent" &&
    asked.text === last.text
  )
    return [...local, fromServer(answer)];
  return local;
}

const fromServer = (t: ChatHistory["turns"][number]): Turn => ({
  id: id(),
  role: t.role,
  text: t.text,
  events: t.events,
  steps: [],
  error: t.error,
});

/** The transcript ends with a message the agent has not answered (the page was reloaded mid-turn). */
export const awaitingReply = (turns: Turn[]): boolean =>
  turns.at(-1)?.role === "user";

/** Text of the last user message when the last turn is an error that a retry may fix. */
export function canRetry(turns: Turn[]): string | null {
  const last = turns.at(-1);
  if (!last || last.role !== "agent" || !last.error || !last.retryable)
    return null;
  for (let i = turns.length - 2; i >= 0; i--)
    if (turns[i].role === "user") return turns[i].text;
  return null;
}

export const stepsForTurn = (
  page: StepsPage | undefined,
  turn: number,
): AgentStep[] => page?.steps.filter((s) => s.turn === turn) ?? [];
