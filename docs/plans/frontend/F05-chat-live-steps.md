# F05 Chat with live agent steps Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show the agent planning its own tool calls live (proof it is not a scripted bot), with Georgian replies.

**Architecture:** `useChat()` sends the message (the POST blocks until the agent finishes, up to 12 steps). While it is pending, `useChatSteps(sessionId, active=true)` polls `/api/chat/{session}/steps` every second and merges running -> done steps in place. The transcript is local component state (messages are not stored server-side for the UI). Events in the reply (`mandate_draft`, `comparison`, `out_of_stock`, `decision`, `loop_limit`) render as inline cards that link to F04/F06/F07.

**Tech Stack:** TanStack Query, shadcn scroll-area/textarea/button/skeleton, lucide icons.

**Spec:** `README.md` finding G6; backend `agent/shopper.py` (`chat`, `steps_since`, `step_label`); ClickUp F05.

## Global Constraints

- Steps poll at 1 s (`POLL_STEPS_MS`), only while the POST is pending.
- `LLM_PROVIDER=mock` -> `/api/chat` is 503: show "agent off, use the form" and reveal the F04 form + F06 buy buttons.
- Busy reply (`busy: true`) is shown as a soft notice, not an error toast.

---

### Task 1: Transcript reducer (pure, tested)

**Files:**
- Create: `frontend/src/features/chat/transcript.ts`, `frontend/src/features/chat/transcript.test.ts`

**Interfaces:**
- Produces: `type Turn = { id: string; role: "user" | "agent"; text: string; events: ChatEvent[]; steps: AgentStep[]; error?: boolean }`, `addUser(turns, text)`, `addAgent(turns, reply: ChatReply)`, `stepsForTurn(page: StepsPage | undefined, turn: number): AgentStep[]`.

- [ ] **Step 1: Failing test**

```ts
import { describe, expect, it } from "vitest";
import { ChatReply, StepsPage } from "@/api/schemas";
import { chatReplyFixture, stepsFixture } from "@/api/fixtures";
import { addAgent, addUser, stepsForTurn } from "./transcript";

describe("transcript", () => {
  it("appends user then agent turns", () => {
    const t = addAgent(addUser([], "მინდა ყურსასმენი"), ChatReply.parse(chatReplyFixture));
    expect(t.map((x) => x.role)).toEqual(["user", "agent"]);
    expect(t[1].events.some((e) => e.type === "decision")).toBe(true);
  });
  it("marks busy replies as errors without events", () => {
    const t = addAgent([], ChatReply.parse({ reply: "...", events: [], error: true, busy: true }));
    expect(t[0].error).toBe(true);
  });
  it("filters live steps to the current turn", () => {
    const page = StepsPage.parse(stepsFixture);
    expect(stepsForTurn(page, 1)).toHaveLength(1);
    expect(stepsForTurn(page, 2)).toHaveLength(0);
  });
});
```

- [ ] **Step 2:** FAIL. **Step 3:** implement (ids via `crypto.randomUUID()`; `stepsForTurn` = `page?.steps.filter(s => s.turn === turn) ?? []`). **Step 4:** PASS, commit.

### Task 2: Chat panel

**Files:**
- Create: `frontend/src/features/chat/chat-panel.tsx`, `frontend/src/features/chat/step-list.tsx`, `frontend/src/features/chat/event-card.tsx`
- Modify: `frontend/src/pages/home-page.tsx`

**Interfaces:**
- Consumes: `useChat`, `useChatSteps`, `useUi((s) => s.sessionId)`, `ChatEvent`, `AgentStep`.

- [ ] **Step 1:** `ChatPanel`: `ScrollArea` with turns; `Textarea` + send button (Enter sends, Shift+Enter newline, disabled while pending). On submit: `setTurns(addUser(...))`, `chat.mutate(text, { onSuccess: r => setTurns(t => addAgent(t, r)) })`. Track `turnNo` (count of user turns) to filter live steps.
- [ ] **Step 2:** `StepList`: one row per step: icon by status (`Loader2` spinning / `CheckCircle2` / `XCircle`), `label_ka`, then `result_ka` when done; `aria-live="polite"` on the list. While pending and no steps yet: 2 skeleton rows.
- [ ] **Step 3:** `EventCard` switch on `type`: `mandate_draft` -> "sign mandate" button (scroll to F04 card), `comparison` -> compact top-3 with real vs claimed discount + "open comparison" (F06), `out_of_stock` -> warning "merchant claimed stock, reservation failed", `decision` -> outcome badge + failed rules (opens F07 panel; sets `currentOrderId` already via hook), `loop_limit` -> "handed to a human".
- [ ] **Step 4:** auto-scroll to bottom on new turn/step (ref + `scrollIntoView({ block: "end" })`, skip when reduced motion prefers instant).
- [ ] **Step 5:** 503 handling: `chat.error instanceof ApiError && chat.error.status === 503` -> inline alert + show F04 form.
- [ ] **Step 6: Verify** with a real LLM (`LLM_PROVIDER=gemini`): "უსადენო ყურსასმენი 300 ლარამდე პარასკევამდე" -> steps appear one by one while waiting, reply arrives, decision card shows. With mock: alert appears. Build + lint + test.
- [ ] **Step 7:** Commit `Frontend: chat with live agent steps and event cards`.
