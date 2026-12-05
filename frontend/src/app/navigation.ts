// App-wide navigation effects mounted once by AppLayout (inside the router).
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { useLocation, useNavigate } from "react-router";

import { onSignedOutError, signedOutTarget } from "@/api/session-cache";

/** A Bearer 401 from any query or mutation (token gone or revoked) sends the user to /login?next=<here>. */
export function useSignedOutRedirect() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  useEffect(
    () =>
      onSignedOutError(qc, () => {
        const to = signedOutTarget(location.pathname, location.search);
        if (to) void navigate(to, { replace: true });
      }),
    [qc, navigate],
  );
}

/**
 * After a client-side navigation, move focus to the main region so keyboard and screen-reader users
 * start at the new page instead of the link they clicked. Skips the first render and same-page changes.
 */
export function useFocusMainOnNavigate(id: string) {
  const { pathname } = useLocation();
  const shown = useRef(pathname);
  useEffect(() => {
    if (shown.current === pathname) return; // first render (StrictMode runs effects twice)
    shown.current = pathname;
    const main = document.getElementById(id);
    if (!main) return;
    const heading = main.querySelector<HTMLElement>("h1");
    if (heading) {
      if (!heading.hasAttribute("tabindex"))
        heading.setAttribute("tabindex", "-1");
      heading.focus({ preventScroll: true });
    } else main.focus({ preventScroll: true });
  }, [pathname, id]);
}
