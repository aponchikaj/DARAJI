import { describe, expect, it } from "vitest";

import { MAX_PHOTO_FILES, checkPhotos } from "./photo-rules";

const file = (name: string, type: string, size = 100) => ({ name, type, size });

describe("checkPhotos", () => {
  it("keeps jpeg, png and webp", () => {
    const r = checkPhotos(0, [
      file("a.jpg", "image/jpeg"),
      file("b.png", "image/png"),
      file("c.webp", "image/webp"),
    ]);
    expect(r.accepted.map((f) => f.name)).toEqual(["a.jpg", "b.png", "c.webp"]);
    expect(r.rejected).toEqual([]);
  });

  it("refuses other types the backend would answer with 415", () => {
    const r = checkPhotos(0, [
      file("a.heic", "image/heic"),
      file("b.gif", "image/gif"),
      file("c.txt", ""),
    ]);
    expect(r.accepted).toEqual([]);
    expect(r.rejected.map((x) => x.reason)).toEqual(["type", "type", "type"]);
  });

  it("refuses files over 8 MB", () =>
    expect(
      checkPhotos(0, [file("big.jpg", "image/jpeg", 8 * 1024 * 1024 + 1)])
        .rejected[0].reason,
    ).toBe("size"));

  it("stops at the per-upload limit, counting files already picked", () => {
    const many = Array.from({ length: 4 }, (_, i) =>
      file(`${i}.jpg`, "image/jpeg"),
    );
    const r = checkPhotos(MAX_PHOTO_FILES - 2, many);
    expect(r.accepted).toHaveLength(2);
    expect(r.rejected.filter((x) => x.reason === "count")).toHaveLength(2);
  });
});
