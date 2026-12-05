// The Supabase access token for /api calls. Small on purpose: endpoints.ts (entry chunk) uses it too.
import { useAuth } from "@/features/auth/session";
import { supabase, supabaseStarted } from "@/lib/supabase";

/** The access token in the auth store, or null when signed out. */
export function accessToken(): string | null {
  return useAuth.getState().session?.access_token ?? null;
}

/**
 * A usable access token. Supabase refreshes the session in the background, but a tab that slept past
 * the expiry still holds the old token in the store: getSession() returns a refreshed one in that case.
 * force=true asks for a new token (after the backend refused the current one).
 */
export async function freshToken(force = false): Promise<string | null> {
  const stored = accessToken();
  // no Supabase (demo), auth not started (tests) or signed out: the store is all there is
  if (!supabase || !supabaseStarted() || !stored) return stored;
  try {
    const { data } = force
      ? await supabase.auth.refreshSession()
      : await supabase.auth.getSession();
    return data.session?.access_token ?? null;
  } catch {
    return force ? null : stored;
  }
}

/**
 * Authorization header for routes that work anonymously but link rows to a signed-in caller
 * (POST /api/chat, POST /api/mandates). Sent as a plain header, not `bearer`: the backend ignores a bad
 * token there, so a failure is never "signed out".
 */
export async function optionalAuth(): Promise<Record<string, string>> {
  const token = await freshToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}
