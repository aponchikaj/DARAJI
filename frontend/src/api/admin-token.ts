// AI-65: operator token for /api/admin/* and /api/demo/* (backend ADMIN_TOKEN).
// Kept in sessionStorage only (cleared with the tab): never in localStorage, a VITE_* variable or the bundle.

const KEY = "daraji.adminToken";

export function isAdminPath(path: string): boolean {
  return path.startsWith("/admin/") || path.startsWith("/demo/");
}

export function getAdminToken(): string {
  try {
    return sessionStorage.getItem(KEY) ?? "";
  } catch {
    return ""; // no storage (private mode, Node tests)
  }
}

export function setAdminToken(value: string): void {
  try {
    if (value) sessionStorage.setItem(KEY, value);
    else sessionStorage.removeItem(KEY);
  } catch {
    // no storage: the token lasts for this request only
  }
}

/** Header for admin/demo calls when a token is stored; {} otherwise. */
export function adminHeaders(path: string): Record<string, string> {
  const token = isAdminPath(path) ? getAdminToken() : "";
  return token ? { "X-Admin-Token": token } : {};
}

/** Asks the operator for the token. `rejected` = the stored token was refused. null = cancelled. */
export type TokenPrompt = (rejected: boolean) => Promise<string | null>;

let prompt: TokenPrompt | null = null;
let pending: Promise<string | null> | null = null;

/** The token dialog registers itself here; returns the unregister function. */
export function registerTokenPrompt(fn: TokenPrompt): () => void {
  prompt = fn;
  return () => {
    if (prompt === fn) prompt = null;
  };
}

/** One dialog at a time: parallel 401s share the same answer. */
export function askAdminToken(rejected: boolean): Promise<string | null> {
  if (!prompt) return Promise.resolve(null);
  pending ??= prompt(rejected).finally(() => {
    pending = null;
  });
  return pending;
}
