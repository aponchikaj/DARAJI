import { describe, expect, it } from "vitest";

import { applyFinalFrame, applyStepFrame } from "./chat-events";
import { stepsFixture } from "./fixtures";
import { AgentStep, ChatFinalFrame, StepsPage } from "./schemas";

const page = StepsPage.parse(stepsFixture);
const step = (over: Partial<AgentStep>): AgentStep =>
  AgentStep.parse({ ...stepsFixture.steps[0], ...over });

describe("applyStepFrame (SSE -> polled steps state)", () => {
  it("starts a page from the first frame", () => {
    const p = applyStepFrame(undefined, step({ i: 3, turn: 2 }));
    expect(p).toMatchObject({ next: 4, busy: true, turn: 2 });
    expect(p.steps.map((s) => s.i)).toEqual([3]);
  });

  it("updates a running step in place (running -> done)", () => {
    const p = applyStepFrame(
      page,
      step({ i: 0, status: "done", result_ka: "დაჯავშნილია" }),
    );
    expect(p.steps).toHaveLength(1);
    expect(p.steps[0]).toMatchObject({
      status: "done",
      result_ka: "დაჯავშნილია",
    });
  });

  it("appends a new step in index order and advances next", () => {
    const p = applyStepFrame(page, step({ i: 2 }));
    const q = applyStepFrame(p, step({ i: 1 }));
    expect(q.steps.map((s) => s.i)).toEqual([0, 1, 2]);
    expect(q.next).toBe(3);
  });

  it("never moves the turn backwards", () =>
    expect(
      applyStepFrame({ ...page, turn: 5 }, step({ i: 9, turn: 4 })).turn,
    ).toBe(5));

  it("final frame ends the turn and keeps the steps", () => {
    const p = applyFinalFrame(
      page,
      ChatFinalFrame.parse({ turn: 2, reply: "ok", error: false }),
    );
    expect(p).toMatchObject({ busy: false, turn: 2, next: 1 });
    expect(p.steps).toEqual(page.steps);
  });
});
