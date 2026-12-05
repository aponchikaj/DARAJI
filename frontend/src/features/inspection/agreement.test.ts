import { describe, expect, it } from "vitest";

import { inspectionFixture } from "@/api/fixtures";
import { InspectionDetail } from "@/api/schemas";

import { agreementBadge } from "./agreement";

const mk = (over: Partial<InspectionDetail>) => ({
  ...InspectionDetail.parse(inspectionFixture),
  ...over,
});

describe("agreementBadge", () => {
  it("shows 3/3 when all samples agree", () =>
    expect(agreementBadge(mk({ samples: 3, agreement: "fine 3/3" }))).toEqual({
      tone: "ok",
      ratio: "3/3",
    }));
  it("warns on a split vote", () =>
    expect(agreementBadge(mk({ samples: 3, agreement: "defect 2/3" }))).toEqual(
      { tone: "warn", ratio: "2/3" },
    ));
  it("warns on disagreement without a ratio", () =>
    expect(agreementBadge(mk({ samples: 3, agreement: "disagree" }))).toEqual({
      tone: "warn",
      ratio: null,
    }));
  it("is null for a mock verdict", () =>
    expect(agreementBadge(mk({ samples: null, agreement: null }))).toBeNull());
  it("is null for a single sample", () =>
    expect(agreementBadge(mk({ samples: 1, agreement: "single" }))).toBeNull());
});
