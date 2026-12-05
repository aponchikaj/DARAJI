import { afterEach, describe, expect, it, vi } from "vitest";
import { z } from "zod";

import { ApiError, buildUrl, errorMessage, request } from "./client";

function mockFetch(status: number, body: unknown) {
  const text = typeof body === "string" ? body : JSON.stringify(body);
  return vi
    .spyOn(globalThis, "fetch")
    .mockResolvedValue(new Response(text, { status }));
}

afterEach(() => vi.restoreAllMocks());

describe("errorMessage", () => {
  it('reads ServiceError {"error"}', () =>
    expect(errorMessage({ error: "მანდატი ვერ მოიძებნა" }, 404)).toBe(
      "მანდატი ვერ მოიძებნა",
    ));
  it('reads HTTPException {"detail": str}', () =>
    expect(errorMessage({ detail: "Shopper off" }, 503)).toBe("Shopper off"));
  it("joins 422 detail list", () =>
    expect(errorMessage({ detail: [{ msg: "a" }, { msg: "b" }] }, 422)).toBe(
      "a; b",
    ));
  it("falls back to the status", () =>
    expect(errorMessage(null, 500)).toContain("500"));
});

describe("buildUrl", () => {
  it("drops empty query values", () => {
    expect(
      buildUrl("/audit", { order_id: undefined, after_seq: 5, full: "" }),
    ).toBe("/api/audit?after_seq=5");
  });
});

describe("request", () => {
  const S = z.object({ ok: z.boolean() });

  it("returns parsed data", async () => {
    mockFetch(200, { ok: true, extra: 1 });
    await expect(request("/x", S)).resolves.toEqual({ ok: true });
  });

  it("sends JSON bodies with a content type", async () => {
    const f = mockFetch(200, { ok: true });
    await request("/x", S, { method: "POST", json: { a: 1 } });
    const init = f.mock.calls[0][1]!;
    expect(init.body).toBe('{"a":1}');
    expect((init.headers as Record<string, string>)["Content-Type"]).toBe(
      "application/json",
    );
  });

  it("maps a 409 purchase error with its step", async () => {
    mockFetch(409, { error: "OUT_OF_STOCK", step: "reserve" });
    const err = await request("/purchase", S).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({
      kind: "http",
      status: 409,
      message: "OUT_OF_STOCK",
      step: "reserve",
    });
  });

  it("flags a response that does not match the schema", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    mockFetch(200, { ok: "yes" });
    await expect(request("/x", S)).rejects.toMatchObject({ kind: "schema" });
  });

  it("maps a network failure", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(
      new TypeError("Failed to fetch"),
    );
    await expect(request("/x", S)).rejects.toMatchObject({
      kind: "network",
      status: 0,
    });
  });
});
