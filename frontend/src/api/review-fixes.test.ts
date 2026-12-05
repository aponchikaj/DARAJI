// Review fixes: schema drift with the chat history, backend limit sync, polling budget, chat re-renders.
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { Message } from "@/features/chat/chat-panel";
import { MAX_COMPLAINT_CHARS } from "@/features/inspection/photo-rules";

import { POLL_AUDIT_HEAD_MS, POLL_LLM_USAGE_MS } from "./hooks";
import { ChatHistory, MAX_TEXT } from "./schemas";

const appPy = readFileSync(
  path.resolve(
    __dirname,
    "../../../backend/src/daraji_backend/orchestrator/app.py",
  ),
  "utf8",
);

describe("chat history decision event (shopper.history drops approval_url)", () => {
  const long = "x".repeat(5_000);
  const parsed = ChatHistory.parse({
    session_id: "web-1",
    busy: false,
    turns: [
      {
        turn: 1,
        role: "agent",
        text: "ok",
        events: [
          {
            type: "decision",
            order_id: "ORD-1",
            outcome: "DENY",
            failed_rules: ["P1"],
            reasons_ka: [long],
            state: "DENIED",
          },
        ],
      },
    ],
  });
  const e = parsed.turns[0].events[0] as { reasons_ka: string[] };

  it("is parsed as a decision, so its reasons keep the text cap", () => {
    expect(e.reasons_ka[0].length).toBeLessThanOrEqual(MAX_TEXT.reason);
  });
});

describe("limits match the backend", () => {
  it("complaint length", () => {
    const m = appPy.match(/^MAX_COMPLAINT_CHARS = (\d+)/m);
    expect(Number(m![1])).toBe(MAX_COMPLAINT_CHARS);
  });
});

describe("polling budget", () => {
  it("the 24 h usage aggregate polls slower than the audit head", () => {
    expect(POLL_LLM_USAGE_MS).toBeGreaterThanOrEqual(30_000);
    expect(POLL_LLM_USAGE_MS).toBeGreaterThan(POLL_AUDIT_HEAD_MS);
  });
});

describe("chat transcript", () => {
  it("Message is memoized (typing must not re-render every turn)", () => {
    expect((Message as unknown as { $$typeof: symbol }).$$typeof).toBe(
      Symbol.for("react.memo"),
    );
  });
});
