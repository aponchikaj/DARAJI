import { describe, expect, it } from "vitest";

import { chatReplyFixture, stepsFixture } from "@/api/fixtures";
import { ChatReply, StepsPage } from "@/api/schemas";

import { addAgent, addUser, stepsForTurn } from "./transcript";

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

  it("filters live steps to one turn", () => {
    const page = StepsPage.parse(stepsFixture);
    expect(stepsForTurn(page, 1)).toHaveLength(1);
    expect(stepsForTurn(page, 2)).toHaveLength(0);
    expect(stepsForTurn(undefined, 1)).toEqual([]);
  });
});
