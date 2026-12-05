// Loading / error / empty states shared by the platform pages. 401 = signed out -> /login?next=,
// 403 = operator only. Other errors show the backend's Georgian message with a retry button.
import type { ReactNode } from "react";
import { Link, Navigate, useLocation } from "react-router";

import { authErrorKind } from "@/api/me";
import { Ka } from "@/components/ka";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

import { loginPath } from "./helpers";

export function Forbidden() {
  const t = useT().platform.common;
  return (
    <Alert>
      <AlertTitle>
        <T>{t.forbidden}</T>
      </AlertTitle>
      <AlertDescription>
        <T>{t.forbiddenLead}</T>
      </AlertDescription>
    </Alert>
  );
}

/** Error view for any failed call (query or mutation result). */
export function ErrorState({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry?: () => void;
}) {
  const t = useT().platform.common;
  const loc = useLocation();
  const kind = authErrorKind(error);
  if (kind === "signedOut")
    return <Navigate to={loginPath(loc.pathname, loc.search)} replace />;
  if (kind === "forbidden") return <Forbidden />;
  return (
    <Alert variant="destructive">
      <AlertTitle>
        <T>{t.error}</T>
      </AlertTitle>
      <AlertDescription className="flex flex-wrap items-center gap-2">
        <Ka className="text-destructive">
          {error instanceof Error ? error.message : String(error)}
        </Ka>
        {onRetry && (
          <Button size="sm" variant="outline" onClick={onRetry}>
            <T>{t.retry}</T>
          </Button>
        )}
      </AlertDescription>
    </Alert>
  );
}

export function LoadingState({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-3" aria-busy="true">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-16 w-full" />
      ))}
    </div>
  );
}

export function EmptyState({
  text,
  children,
}: {
  text: string;
  children?: ReactNode;
}) {
  return (
    <div className="space-y-3 py-8 text-center">
      <T as="p" className="text-muted-foreground">
        {text}
      </T>
      {children}
    </div>
  );
}

type QueryLike<D> = {
  data: D | undefined;
  error: unknown;
  isPending: boolean;
  refetch: () => unknown;
};

/** Renders loading, error or empty; children get the data once it is there. */
export function QueryState<D>({
  query,
  empty,
  isEmpty,
  rows,
  children,
}: {
  query: QueryLike<D>;
  empty?: string;
  isEmpty?: (data: D) => boolean;
  rows?: number;
  children: (data: D) => ReactNode;
}) {
  if (query.data === undefined) {
    if (query.error)
      return (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      );
    return <LoadingState rows={rows} />;
  }
  if (empty && isEmpty?.(query.data)) return <EmptyState text={empty} />;
  return <>{children(query.data)}</>;
}

/** "Load more" for an infinite cursor list. */
export function LoadMore({
  hasNextPage,
  isFetchingNextPage,
  fetchNextPage,
}: {
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  fetchNextPage: () => unknown;
}) {
  const t = useT().platform.common;
  if (!hasNextPage) return null;
  return (
    <div className="flex justify-center pt-2">
      <Button
        variant="outline"
        onClick={() => void fetchNextPage()}
        disabled={isFetchingNextPage}
      >
        <T>{isFetchingNextPage ? t.loadingMore : t.loadMore}</T>
      </Button>
    </div>
  );
}

/** Small link-list helper for pages that point to each other. */
export function LinkList({
  links,
}: {
  links: { to: string; label: string }[];
}) {
  return (
    <ul className="flex flex-wrap gap-2">
      {links.map((l) => (
        <li key={l.to}>
          <Button asChild variant="outline" size="sm">
            <Link to={l.to}>
              <T>{l.label}</T>
            </Link>
          </Button>
        </li>
      ))}
    </ul>
  );
}
