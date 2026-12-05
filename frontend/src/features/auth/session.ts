// Auth session state (Zustand) fed by Supabase onAuthStateChange. Server data still lives in TanStack Query.
import type { Session, User } from "@supabase/supabase-js";
import { create } from "zustand";

import { supabase } from "@/lib/supabase";

import { profileOf, type Profile } from "./profile";

type Status = "loading" | "signedOut" | "signedIn" | "unavailable";

type AuthState = { status: Status; session: Session | null; user: User | null };

export const useAuth = create<AuthState>()(() => ({
  status: supabase ? "loading" : "unavailable",
  session: null,
  user: null,
}));

function apply(session: Session | null) {
  useAuth.setState({
    session,
    user: session?.user ?? null,
    status: session ? "signedIn" : "signedOut",
  });
}

/** Call once at startup; returns the unsubscribe. */
export function startAuth(): () => void {
  if (!supabase) return () => {};
  void supabase.auth.getSession().then(({ data }) => apply(data.session));
  const { data } = supabase.auth.onAuthStateChange((_event, session) => apply(session));
  return () => data.subscription.unsubscribe();
}

export const useUser = () => useAuth((s) => s.user);
export function useProfile(): Profile {
  return profileOf(useAuth((s) => s.user));
}
export const useIsOperator = () => useProfile().role === "operator";
