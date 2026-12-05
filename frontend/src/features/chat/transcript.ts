// Chat transcript kept in the browser (the backend keeps the LLM history, not a UI transcript).
import type { AgentStep, ChatEvent, ChatReply, StepsPage } from "@/api/schemas";

export type Turn = {
  id: string;
  role: "user" | "agent";
  text: string;
  events: ChatEvent[];
  steps: AgentStep[];
  error?: boolean;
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
    provider: r.provider,
  },
];

export const stepsForTurn = (
  page: StepsPage | undefined,
  turn: number,
): AgentStep[] => page?.steps.filter((s) => s.turn === turn) ?? [];
