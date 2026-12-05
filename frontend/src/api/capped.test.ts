import { describe, expect, it } from "vitest";

import { ChatReply, MAX_TEXT } from "./schemas";

describe("LLM and merchant text caps (AI-45)", () => {
  it("clips a runaway reply and keeps short text unchanged", () => {
    const long = "ა".repeat(MAX_TEXT.reply + 500);
    const r = ChatReply.parse({ reply: long, events: [] });
    expect(r.reply).toHaveLength(MAX_TEXT.reply);
    expect(r.reply.endsWith("…")).toBe(true);
    expect(ChatReply.parse({ reply: "გამარჯობა", events: [] }).reply).toBe(
      "გამარჯობა",
    );
  });

  it("keeps markup as plain text (React escapes it; nothing is parsed)", () => {
    const r = ChatReply.parse({
      reply: "<img src=x onerror=alert(1)>",
      events: [],
    });
    expect(r.reply).toBe("<img src=x onerror=alert(1)>");
  });
});
