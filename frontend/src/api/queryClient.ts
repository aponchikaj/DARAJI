// One QueryClient for the app. Failed mutations toast their Georgian message; failed queries
// toast only once they had data (a polling blip), the first-load error is shown by the screen itself.
// A Bearer 401 ("signed out") is not toasted: the app sends the user to /login (session-cache.ts).
import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { ApiError, authErrorKind } from "./client";

const signedOut = (e: unknown) => authErrorKind(e) === "signedOut";

export function createQueryClient(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({
      onError: (error, query) => {
        if (query.state.data !== undefined && !signedOut(error))
          toast.error(error.message, { id: `q:${query.queryHash}` });
      },
    }),
    mutationCache: new MutationCache({
      onError: (error, _vars, _ctx, mutation) => {
        if (mutation.meta?.silent || signedOut(error)) return;
        toast.error(error.message);
      },
    }),
    defaultOptions: {
      queries: {
        staleTime: 1_000,
        refetchOnWindowFocus: false,
        // 4xx will not fix itself; retry only network errors and 5xx
        retry: (count, error) =>
          count < 2 &&
          !(
            error instanceof ApiError &&
            error.status >= 400 &&
            error.status < 500
          ),
      },
      // never queue a click while health says the backend is down (onlineManager offline): send it now
      // and show the error, instead of a button spinning until the server comes back and then acting
      mutations: { retry: false, networkMode: "always" },
    },
  });
}

declare module "@tanstack/react-query" {
  interface Register {
    mutationMeta: { silent?: boolean };
  }
}
