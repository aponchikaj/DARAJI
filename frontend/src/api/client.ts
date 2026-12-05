// One fetch wrapper for /api: every response is parsed with its Zod schema at the boundary.
// Backend error bodies: ServiceError -> {"error": "<ka>"}, HTTPException -> {"detail": "<text>"},
// request validation (422) -> {"detail": [{loc, msg}]}, /api/purchase 409 -> {"error", "step"}.
import type { z } from "zod";

import {
  adminHeaders,
  askAdminToken,
  getAdminToken,
  isAdminPath,
  setAdminToken,
} from "./admin-token";

export const API_BASE = (import.meta.env.VITE_API_BASE_URL || "/api").replace(
  /\/$/,
  "",
);

export type ApiErrorKind = "http" | "network" | "schema";

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number; // 0 when the request never got a response
  readonly step?: string; // /api/purchase: which merchant step failed

  constructor(
    kind: ApiErrorKind,
    status: number,
    message: string,
    step?: string,
  ) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.step = step;
  }
}

/** Pull a readable message out of any backend error body. */
export function errorMessage(body: unknown, status: number): string {
  if (body && typeof body === "object") {
    const b = body as Record<string, unknown>;
    if (typeof b.error === "string" && b.error) return b.error;
    if (typeof b.detail === "string" && b.detail) return b.detail;
    if (Array.isArray(b.detail)) {
      const parts = b.detail
        .map((d) =>
          d && typeof d === "object" && "msg" in d
            ? String((d as { msg: unknown }).msg)
            : "",
        )
        .filter(Boolean);
      if (parts.length) return parts.join("; ");
    }
  }
  return `სერვერის შეცდომა (${status})`;
}

type Init = Omit<RequestInit, "body"> & {
  json?: unknown;
  body?: BodyInit;
  query?: Record<string, unknown>;
};

export function buildUrl(
  path: string,
  query?: Record<string, unknown>,
): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const s = qs.toString();
  return `${API_BASE}${path}${s ? `?${s}` : ""}`;
}

export async function request<S extends z.ZodType>(
  path: string,
  schema: S,
  init: Init = {},
): Promise<z.infer<S>> {
  const { json, query, headers, ...rest } = init;
  const send = async (): Promise<Response> => {
    try {
      return await fetch(buildUrl(path, query), {
        ...rest,
        headers: {
          Accept: "application/json",
          ...(json !== undefined && { "Content-Type": "application/json" }),
          ...adminHeaders(path),
          ...headers,
        },
        body: json !== undefined ? JSON.stringify(json) : rest.body,
      });
    } catch {
      throw new ApiError("network", 0, "სერვერთან კავშირი ვერ დამყარდა");
    }
  };

  let res = await send();
  // AI-65: admin/demo route refused the token -> ask the operator (dialog) and retry; at most twice.
  for (
    let tries = 0;
    res.status === 401 && isAdminPath(path) && tries < 2;
    tries++
  ) {
    const token = await askAdminToken(Boolean(getAdminToken()));
    if (!token) break;
    setAdminToken(token);
    res = await send();
  }
  if (res.status === 401 && isAdminPath(path)) setAdminToken(""); // drop a refused token

  const text = await res.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }

  if (!res.ok) {
    const step =
      body && typeof body === "object" && "step" in body
        ? String((body as { step: unknown }).step)
        : undefined;
    throw new ApiError(
      "http",
      res.status,
      errorMessage(body, res.status),
      step,
    );
  }

  const parsed = schema.safeParse(body);
  if (!parsed.success) {
    console.error(
      `[api] ${path}: response does not match schema`,
      parsed.error.issues,
      body,
    );
    throw new ApiError(
      "schema",
      res.status,
      `პასუხის ფორმატი არასწორია (${path})`,
    );
  }
  return parsed.data;
}
