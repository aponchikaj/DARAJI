import { ShieldAlert } from "lucide-react";
import type { ReactNode } from "react";
import { Link, Navigate, useLocation } from "react-router";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useMe } from "@/api/me.hooks";
import { ErrorState } from "@/features/platform/query-state";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

import { useAuth } from "./session";

/** Signed-in only: others go to /login?next=<here>. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const status = useAuth((s) => s.status);
  const loc = useLocation();
  if (status === "loading")
    return <Skeleton className="h-72 w-full rounded-2xl" />;
  if (status !== "signedIn")
    return (
      <Navigate
        to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`}
        replace
      />
    );
  return children;
}

/**
 * Operator view. The role comes from the backend profile (GET /api/me, the profiles table), never from
 * Supabase user_metadata, which the user can edit. The backend still answers 403 to non-operators.
 */
export function RequireOperator({ children }: { children: ReactNode }) {
  const status = useAuth((s) => s.status);
  // without Supabase there are no roles: keep the console reachable for the demo
  if (status === "unavailable") return children;
  return (
    <RequireAuth>
      <OperatorGate>{children}</OperatorGate>
    </RequireAuth>
  );
}

function OperatorGate({ children }: { children: ReactNode }) {
  const t = useT();
  const me = useMe();
  if (me.data === undefined) {
    if (me.error)
      return <ErrorState error={me.error} onRetry={() => void me.refetch()} />;
    return <Skeleton className="h-72 w-full rounded-2xl" />;
  }
  if (me.data.role === "operator") return children;
  return (
    <div className="mx-auto max-w-md space-y-4 py-20 text-center">
      <ShieldAlert
        className="mx-auto size-8 text-muted-foreground"
        aria-hidden
      />
      <T as="h1" className="text-xl font-semibold">
        {t.auth.operatorOnly}
      </T>
      <T as="p" className="text-muted-foreground">
        {t.auth.operatorOnlyLead}
      </T>
      <Button asChild>
        <Link to="/account/settings#operator">
          <T>{t.auth.openSettings}</T>
        </Link>
      </Button>
    </div>
  );
}
