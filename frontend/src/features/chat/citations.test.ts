import { describe, expect, it } from "vitest";

import { ChatEvent } from "@/api/schemas";

import { collectSources, splitCitations } from "./citations";

describe("splitCitations", () => {
  it("returns plain text unchanged", () =>
    expect(splitCitations("no sources here")).toEqual([
      { type: "text", text: "no sources here" },
    ]));

  it("splits markers out of the text, in order", () =>
    expect(
      splitCitations("Held 7 days [kb:hold-1]. Refund [kb:refund-2]"),
    ).toEqual([
      { type: "text", text: "Held 7 days " },
      { type: "cite", id: "hold-1" },
      { type: "text", text: ". Refund " },
      { type: "cite", id: "refund-2" },
    ]));

  it("handles adjacent and comma-separated markers", () =>
    expect(splitCitations("[kb:a][kb:b, kb:c]")).toEqual([
      { type: "cite", id: "a" },
      { type: "cite", id: "b" },
      { type: "cite", id: "c" },
    ]));

  it("leaves other brackets and an empty marker as text", () =>
    expect(splitCitations("[note] and [kb:]")).toEqual([
      { type: "text", text: "[note] and [kb:]" },
    ]));

  it("keeps Georgian text around a marker", () =>
    expect(splitCitations("ფული იბლოკება [kb:hold-1]")).toEqual([
      { type: "text", text: "ფული იბლოკება " },
      { type: "cite", id: "hold-1" },
    ]));
});

describe("collectSources", () => {
  it("uses kb_sources ids and chunks, then cited ids, unique", () => {
    const events = [
      ChatEvent.parse({ type: "kb_sources", ids: ["a", "b"] }),
      ChatEvent.parse({
        type: "kb_sources",
        ids: [],
        chunks: [{ id: "c", title: "Hold", verified: false }],
      }),
    ];
    const s = collectSources(events, "x [kb:a] y [kb:z]");
    expect(s.map((x) => x.id)).toEqual(["a", "b", "c", "z"]);
    expect(s.find((x) => x.id === "c")?.verified).toBe(false);
  });

  it("is empty without events or markers", () =>
    expect(collectSources([], "plain")).toEqual([]));
});
