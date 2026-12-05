import { describe, expect, it } from "vitest";

import {
  chatReplyErrorFixture,
  chatReplyFixture,
  stepsFixture,
} from "@/api/fixtures";
import { ChatHistory, ChatReply, StepsPage } from "@/api/schemas";

import {
  addAgent,
  addUser,
  canRetry,
  awaitingReply,
  mergeHistory,
  stepsForTurn,
} from "./transcript";

describe("transcript", () => {
  it("appends user then agent turns", () => {
    const t = addAgent(
      addUser([], "მინდა ყურსასმენი"),
      ChatReply.parse(chatReplyFixture),
    );
    expect(t.map((x) => x.role)).toEqual(["user", "agent"]);
    expect(t[1].events.some((e) => e.type === "decision")).toBe(true);
    expect(t[1].steps).toHaveLength(1);
  });

  it("marks error replies", () => {
    const t = addAgent(
      [],
      ChatReply.parse({ reply: "...", events: [], error: true, busy: true }),
    );
    expect(t[0]).toMatchObject({ role: "agent", error: true, steps: [] });
  });

  it("offers a retry only after a retryable error", () => {
    const base = addUser([], "ყურსასმენი");
    const retry = addAgent(base, ChatReply.parse(chatReplyErrorFixture));
    expect(retry[1]).toMatchObject({
      errorKind: "unavailable",
      retryable: true,
    });
    expect(canRetry(retry)).toBe("ყურსასმენი");
    const refused = addAgent(
      base,
      ChatReply.parse({
        ...chatReplyErrorFixture,
        error_kind: "refused",
        retryable: false,
      }),
    );
    expect(canRetry(refused)).toBeNull();
    expect(
      canRetry(addAgent(base, ChatReply.parse(chatReplyFixture))),
    ).toBeNull();
    expect(canRetry(base)).toBeNull();
    expect(canRetry([])).toBeNull();
  });

  it("filters live steps to one turn", () => {
    const page = StepsPage.parse(stepsFixture);
    expect(stepsForTurn(page, 1)).toHaveLength(1);
    expect(stepsForTurn(page, 2)).toHaveLength(0);
    expect(stepsForTurn(undefined, 1)).toEqual([]);
  });

  describe("mergeHistory (AI-68)", () => {
    const server = ChatHistory.parse({
      session_id: "s",
      busy: false,
      turns: [
        { turn: 1, role: "user", text: "hi", events: [] },
        {
          turn: 1,
          role: "agent",
          text: "ok",
          events: [{ type: "loop_limit" }],
          error: true,
        },
      ],
    });

    it("hydrates an empty local transcript from the server", () => {
      const t = mergeHistory([], server);
      expect(t.map((x) => [x.role, x.text])).toEqual([
        ["user", "hi"],
        ["agent", "ok"],
      ]);
      expect(t[1]).toMatchObject({ error: true, steps: [] });
      expect(t[1].events).toHaveLength(1);
    });

    it("never overwrites a local transcript", () => {
      const local = addUser([], "local only");
      expect(mergeHistory(local, server)).toBe(local);
      const empty = ChatHistory.parse({ session_id: "s", turns: [] });
      expect(mergeHistory(local, empty)).toBe(local);
      expect(mergeHistory([], empty)).toEqual([]);
    });

    it("appends the reply to a message sent just before a reload", () => {
      const local = addUser([], "hi");
      expect(awaitingReply(local)).toBe(true);
      const t = mergeHistory(local, server);
      expect(t.map((x) => [x.role, x.text])).toEqual([
        ["user", "hi"],
        ["agent", "ok"],
      ]);
      expect(t[0]).toBe(local[0]); // local turns kept as they are
      expect(awaitingReply(t)).toBe(false);
      expect(mergeHistory(t, server)).toBe(t); // idempotent
    });

    it("does not append a reply to a different message", () => {
      const local = addUser([], "something else");
      expect(mergeHistory(local, server)).toBe(local);
      const running = ChatHistory.parse({
        session_id: "s",
        busy: true,
        turns: [{ turn: 1, role: "user", text: "hi", events: [] }],
      });
      const asked = addUser([], "hi");
      expect(mergeHistory(asked, running)).toBe(asked); // still running: nothing yet
    });
  });
});
