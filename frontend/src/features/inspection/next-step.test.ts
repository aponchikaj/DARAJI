import { describe, expect, it } from "vitest";

import { photosResultFixture } from "@/api/fixtures";
import { PhotosResult } from "@/api/schemas";

import { nextStep } from "./next-step";

const base = PhotosResult.parse(photosResultFixture);
const withAction = (kind: PhotosResult["action"]["kind"]): PhotosResult => ({
  ...base,
  action: { ...base.action, kind },
});

describe("nextStep", () => {
  it("minor -> offer with the amount", () =>
    expect(nextStep(base)).toEqual({
      kind: "offer",
      amount: 160.65,
      asks: [],
    }));

  it("unclear -> asks for the specific shots", () => {
    const r: PhotosResult = {
      ...withAction("ask_more_evidence"),
      verdict: {
        ...base.verdict!,
        evidence_quality: "unclear",
        missing_evidence_ka: ["ფოტო ზემოდან"],
      },
    };
    expect(nextStep(r)).toEqual({
      kind: "more_evidence",
      asks: ["ფოტო ზემოდან"],
    });
  });

  it("fraud or unsure -> human", () =>
    expect(nextStep(withAction("human_review")).kind).toBe("human"));

  it.each(["capture_full", "capture_partial", "release"] as const)(
    "%s -> done",
    (k) => expect(nextStep(withAction(k)).kind).toBe("done"),
  );
});
