import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { z } from "zod";

import {
  adminHeaders,
  getAdminToken,
  registerTokenPrompt,
  setAdminToken,
} from "./admin-token";
import { ApiError, request } from "./client";

function memoryStorage(): Storage {
  const m = new Map<string, string>();
  return {
    get length() {
      return m.size;
    },
    clear: () => m.clear(),
    getItem: (k) => m.get(k) ?? null,
    key: (i) => [...m.keys()][i] ?? null,
    removeItem: (k) => void m.delete(k),
    setItem: (k, v) => void m.set(k, String(v)),
  };
}

const S = z.object({ ok: z.boolean() });
const res = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status });
const sentToken = (f: ReturnType<typeof vi.spyOn>, call: number) =>
  (f.mock.calls[call][1]!.headers as Record<string, string>)["X-Admin-Token"];

beforeEach(() => vi.stubGlobal("sessionStorage", memoryStorage()));
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("admin token storage", () => {
  it("adds X-Admin-Token only to /admin and /demo paths", () => {
    setAdminToken("abc");
    expect(adminHeaders("/admin/payments")).toEqual({ "X-Admin-Token": "abc" });
    expect(adminHeaders("/demo/reset")).toEqual({ "X-Admin-Token": "abc" });
    expect(adminHeaders("/orders")).toEqual({});
    expect(adminHeaders("/orders/ORD-1/human")).toEqual({});
    setAdminToken("");
    expect(adminHeaders("/admin/payments")).toEqual({});
  });

  it("survives missing storage", () => {
    vi.stubGlobal("sessionStorage", undefined);
    expect(() => setAdminToken("x")).not.toThrow();
    expect(getAdminToken()).toBe("");
  });
});

describe("request on a 401 from an admin route", () => {
  it("prompts, stores the token in sessionStorage and retries", async () => {
    const f = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(res(401, { detail: "no" }))
      .mockResolvedValueOnce(res(200, { ok: true }));
    const ask = vi.fn(async () => "t0ken");
    const off = registerTokenPrompt(ask);
    await expect(
      request("/admin/payments", S, { method: "POST", json: {} }),
    ).resolves.toEqual({ ok: true });
    off();
    expect(ask).toHaveBeenCalledWith(false);
    expect(sentToken(f, 0)).toBeUndefined();
    expect(sentToken(f, 1)).toBe("t0ken");
    expect(sessionStorage.getItem("daraji.adminToken")).toBe("t0ken");
  });

  it("drops a refused token and throws when the operator cancels", async () => {
    setAdminToken("old");
    vi.spyOn(globalThis, "fetch").mockResolvedValue(res(401, { detail: "x" }));
    const ask = vi.fn(async () => null);
    const off = registerTokenPrompt(ask);
    const err = await request("/demo/reset", S, { method: "POST" }).catch(
      (e: unknown) => e,
    );
    off();
    expect(ask).toHaveBeenCalledWith(true);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 401 });
    expect(getAdminToken()).toBe("");
  });

  it("never prompts for other routes", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(res(401, { detail: "x" }));
    const ask = vi.fn(async () => "t");
    const off = registerTokenPrompt(ask);
    await expect(request("/orders", S)).rejects.toMatchObject({ status: 401 });
    off();
    expect(ask).not.toHaveBeenCalled();
  });
});
