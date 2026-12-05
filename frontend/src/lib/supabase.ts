// Supabase is used in the browser for AUTH ONLY (decision 2026-12-06): sign up, sign in, profile metadata.
// App data (mandates, orders, audit) stays in the RLS-locked `daraji` schema and is read through /api.
//
// supabase-js (~190 kB) is loaded on first use, not in the entry chunk: `supabase` is a small facade
// whose auth methods forward to the real client once `import()` resolves. Callers keep the same API
// (`supabase?.auth.getSession()`, `supabase.auth.onAuthStateChange(...)`).
import type { SupabaseClient } from "@supabase/supabase-js";

const url = import.meta.env.VITE_SUPABASE_URL as string | undefined;
const key = import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined;

type Auth = SupabaseClient["auth"];
type LazyAuth = Pick<
  Auth,
  | "getSession"
  | "refreshSession"
  | "onAuthStateChange"
  | "signInWithPassword"
  | "signUp"
  | "signOut"
  | "resetPasswordForEmail"
  | "updateUser"
>;

let client: Promise<SupabaseClient> | null = null;

/** The real client (loaded once); null when the env is not set. */
export function loadSupabase(): Promise<SupabaseClient> | null {
  if (!url || !key) return null;
  client ??= import("@supabase/supabase-js").then(({ createClient }) =>
    createClient(url, key, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        storageKey: "daraji.auth",
      },
    }),
  );
  return client;
}

/** Whether the client was asked for yet (startAuth does that at startup; tests never do). */
export function supabaseStarted(): boolean {
  return client !== null;
}

/** Forward one promise-returning auth method to the loaded client. */
function later<K extends Exclude<keyof LazyAuth, "onAuthStateChange">>(
  name: K,
): LazyAuth[K] {
  return ((...args: unknown[]) =>
    loadSupabase()!.then((c) =>
      (c.auth[name] as (...a: unknown[]) => unknown).apply(c.auth, args),
    )) as unknown as LazyAuth[K];
}

/** Subscribes as soon as the client is loaded; unsubscribe works before and after that. */
const onAuthStateChange = ((
  callback: Parameters<Auth["onAuthStateChange"]>[0],
) => {
  let sub: { unsubscribe: () => void } | null = null;
  let cancelled = false;
  void loadSupabase()!.then((c) => {
    if (!cancelled) sub = c.auth.onAuthStateChange(callback).data.subscription;
  });
  return {
    data: {
      subscription: {
        id: "lazy",
        callback,
        unsubscribe: () => {
          cancelled = true;
          sub?.unsubscribe();
        },
      },
    },
  };
}) as unknown as Auth["onAuthStateChange"];

/** null when the env is not set: the site still works, accounts are shown as unavailable. */
export const supabase: { auth: LazyAuth } | null =
  url && key
    ? {
        auth: {
          getSession: later("getSession"),
          refreshSession: later("refreshSession"),
          onAuthStateChange,
          signInWithPassword: later("signInWithPassword"),
          signUp: later("signUp"),
          signOut: later("signOut"),
          resetPasswordForEmail: later("resetPasswordForEmail"),
          updateUser: later("updateUser"),
        },
      }
    : null;
