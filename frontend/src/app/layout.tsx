import { NavLink, Outlet } from "react-router";

import { BackendStatus } from "@/components/backend-status";
import { Ka } from "@/components/ka";
import { S } from "@/lib/strings";
import { cn } from "@/lib/utils";

const links = [
  { to: "/", label: S.nav.agent },
  { to: "/review", label: S.nav.review },
  { to: "/audit", label: S.nav.audit },
];

export function AppLayout() {
  return (
    <div className="flex min-h-dvh flex-col bg-background text-foreground">
      <header className="sticky top-0 z-10 border-b bg-background/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
          <NavLink to="/" className="flex items-baseline gap-2">
            <span className="font-semibold tracking-tight">DARAJI</span>
            <Ka className="text-sm text-muted-foreground">{S.app.name}</Ka>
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
                <Ka>{l.label}</Ka>
              </NavLink>
            ))}
          </nav>
          <BackendStatus className="ml-auto" />
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}
