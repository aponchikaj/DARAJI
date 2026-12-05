import { NavLink, Outlet } from "react-router";

import { BackendAlert } from "@/components/backend-status";
import { LanguageSwitch } from "@/components/language-switch";
import { LlmChip } from "@/components/llm-chip";
import { DemoToggle, DemoToolbar } from "@/features/demo/demo-toolbar";
import { useHtmlLang, useT } from "@/i18n";
import { T } from "@/i18n/t";
import { cn } from "@/lib/utils";

import { useFocusMainOnNavigate, useSignedOutRedirect } from "./navigation";

export function AppLayout() {
  useHtmlLang();
  useSignedOutRedirect();
  useFocusMainOnNavigate("main");
  const t = useT();
  const links = [
    { to: "/", label: t.nav.agent },
    { to: "/review", label: t.nav.review },
    { to: "/audit", label: t.nav.audit },
  ];

  return (
    <div className="flex min-h-dvh flex-col bg-background text-foreground">
      <header className="sticky top-0 z-10 border-b bg-background/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
          <NavLink to="/" className="font-semibold tracking-tight" lang="en">
            DARAJI
          </NavLink>
          <nav
            aria-label="main"
            className="order-last flex w-full gap-1 text-sm sm:order-none sm:w-auto"
          >
            {links.map((l) => (
              <NavLink
                key={l.to}
                to={l.to}
                end
                className={({ isActive }) =>
                  cn(
                    "rounded-md px-2.5 py-1.5 transition-colors hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                    isActive
                      ? "bg-muted font-medium text-foreground"
                      : "text-muted-foreground",
                  )
                }
              >
                <T>{l.label}</T>
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-1">
            <LlmChip className="mr-1" />
            <DemoToggle />
            <LanguageSwitch />
          </div>
        </div>
        <DemoToolbar />
        <BackendAlert />
      </header>
      <main
        id="main"
        tabIndex={-1}
        className="mx-auto w-full max-w-6xl flex-1 px-4 py-6"
      >
        <Outlet />
      </main>
    </div>
  );
}

/** Shown while a lazy route chunk loads on first visit. */
export function RouteLoading() {
  return <div className="min-h-dvh bg-background" aria-busy="true" />;
}
