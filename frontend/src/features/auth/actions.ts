// Thin wrappers over supabase.auth that return a typed error code the UI can translate.
import type { AuthError } from "@supabase/supabase-js";

import { supabase } from "@/lib/supabase";

import type { Profile } from "./profile";

export type AuthErrorCode =
  | "invalid_credentials"
  | "user_exists"
  | "weak_password"
  | "rate_limited"
  | "unavailable"
  | "network"
  | "unknown";

export type Result = { ok: true } | { ok: false; code: AuthErrorCode };

function codeOf(error: AuthError | Error): AuthErrorCode {
  const code = "code" in error ? (error.code as string | undefined) : undefined;
  if (code === "invalid_credentials") return "invalid_credentials";
  if (code === "user_already_exists" || code === "email_exists") return "user_exists";
  if (code === "weak_password") return "weak_password";
  if (code === "over_request_rate_limit" || code === "over_email_send_rate_limit") return "rate_limited";
  if ("status" in error && error.status === 0) return "network";
  if (error.name === "AuthRetryableFetchError" || error.message.includes("fetch")) return "network";
  return "unknown";
}

async function run(fn: () => Promise<{ error: AuthError | null }>): Promise<Result> {
  if (!supabase) return { ok: false, code: "unavailable" };
  try {
    const { error } = await fn();
    return error ? { ok: false, code: codeOf(error) } : { ok: true };
  } catch (e) {
    return { ok: false, code: codeOf(e as Error) };
  }
}

export function signIn(email: string, password: string) {
  return run(() => supabase!.auth.signInWithPassword({ email, password }));
}

export function signUp(email: string, password: string, meta: Pick<Profile, "full_name" | "locale">) {
  return run(() =>
    supabase!.auth.signUp({
      email,
      password,
      options: { data: { ...meta, role: "user" }, emailRedirectTo: `${location.origin}/account` },
    }),
  );
}

export function signOut() {
  return run(() => supabase!.auth.signOut());
}

export function sendReset(email: string) {
  return run(() =>
    supabase!.auth.resetPasswordForEmail(email, { redirectTo: `${location.origin}/reset-password` }),
  );
}

export function setPassword(password: string) {
  return run(() => supabase!.auth.updateUser({ password }));
}

export function updateProfile(patch: Partial<Profile>) {
  return run(() => supabase!.auth.updateUser({ data: patch }));
}
