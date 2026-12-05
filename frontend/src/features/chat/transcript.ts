// Chat transcript kept in the browser (the backend keeps the LLM history, not a UI transcript).
import type {
  AgentStep,
  ChatEvent,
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
