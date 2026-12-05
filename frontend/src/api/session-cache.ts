// What happens to client data when the signed-in user changes, and when a Bearer call says "signed out".
// Kept out of React so it is tested with a plain QueryClient.
import type { QueryClient } from "@tanstack/react-query";

import { useAuth } from "@/features/auth/session";
import { useUi } from "@/store/ui";

import { authErrorKind } from "./client";

/** Drop everything cached for one user (["me", uid, ...] and ["admin", uid, ...]) and stop its fetches. */
export function clearUserCaches(qc: QueryClient, uid: string): void {
  for (const queryKey of [
    ["me", uid],
    ["admin", uid],
  ]) {
    void qc.cancelQueries({ queryKey });
    qc.removeQueries({ queryKey });
  }
}

/**
 * When the signed-in user leaves (sign out, or another account signs in on this browser): forget the
 * previous user's server data and start a new agent chat, so the next person sees neither that user's
 * lists nor their transcript (kept in localStorage). Returns the unsubscribe.
 */
export function watchUserChange(qc: QueryClient): () => void {
  let prev = useAuth.getState().user?.id ?? "";
  return useAuth.subscribe((s) => {
    const uid = s.user?.id ?? "";
    if (uid === prev) return;
    const left = prev;
    prev = uid;
    if (!left) return; // signed in (or the session loaded): nothing to forget
    clearUserCaches(qc, left);
    useUi.getState().resetSession();
  });
}

/** Call `onSignedOut` whenever a query or mutation fails with a Bearer 401. Returns the unsubscribe. */
export function onSignedOutError(
  qc: QueryClient,
  onSignedOut: () => void,
): () => void {
  const isSignedOut = (e: unknown) => authErrorKind(e) === "signedOut";
  const offQueries = qc.getQueryCache().subscribe((event) => {
    if (
      event.type === "updated" &&
      event.action.type === "error" &&
      isSignedOut(event.action.error)
    )
      onSignedOut();
  });
  const offMutations = qc.getMutationCache().subscribe((event) => {
    if (
      event.type === "updated" &&
      event.action.type === "error" &&
      isSignedOut(event.action.error)
    )
      onSignedOut();
  });
  return () => {
    offQueries();
    offMutations();
  };
}

/** Where a signed-out user goes: /login?next=<here>; null when already on an auth page. */
export function signedOutTarget(pathname: string, search = ""): string | null {
  if (/^\/(login|signup|forgot-password|reset-password)(\/|$)/.test(pathname))
    return null;
  return `/login?next=${encodeURIComponent(pathname + search)}`;
}
