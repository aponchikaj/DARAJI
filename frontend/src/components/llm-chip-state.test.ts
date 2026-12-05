import { describe, expect, it } from "vitest";

import { healthFixture } from "@/api/fixtures";
import { Health, type LlmStatus } from "@/api/schemas";

import { chipState, providerName } from "./llm-chip-state";

const base = Health.parse(healthFixture);
const st = (over: Partial<LlmStatus> = {}): LlmStatus => ({
  primary: "gemini",
  backup: "groq",
  breaker_open: false,
  last_provider: "gemini",
  fallbacks: 0,
  ...over,
});

describe("chipState", () => {
  it("is off in mock mode", () => {
    expect(chipState({ ...base, llm: "mock", llm_status: null })).toBe("off");
    expect(chipState({ ...base, llm_status: null })).toBe("off");
  });
  it("is primary when the breaker is closed", () =>
    expect(chipState({ ...base, llm_status: st() })).toBe("primary"));
  it("is backup when the breaker is open", () =>
    expect(chipState({ ...base, llm_status: st({ breaker_open: true }) })).toBe(
      "backup",
    ));
  it("is backup when the last answer came from the backup", () =>
    expect(
      chipState({ ...base, llm_status: st({ last_provider: "groq" }) }),
    ).toBe("backup"));
  it("stays primary without a backup configured", () =>
    expect(
      chipState({
        ...base,
        llm_status: st({ backup: null, breaker_open: true }),
      }),
    ).toBe("primary"));
  it("treats an older backend without llm_status as primary", () => {
    const { llm_status: _drop, ...old } = base;
    expect(chipState(old)).toBe("primary");
  });
  it("names providers", () => {
    expect(providerName("gemini")).toBe("Gemini");
    expect(providerName(null)).toBe("LLM");
  });
});
