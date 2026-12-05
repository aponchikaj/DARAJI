import { createBrowserRouter } from "react-router";

import { HomePage } from "@/pages/home-page";
import { NotFoundPage } from "@/pages/not-found-page";

import { AppLayout, RouteLoading } from "./layout";
import { platformRoutes } from "./routes-platform";

// Review and audit load on first visit (route-level code splitting); the agent page is the entry point.
export const router = createBrowserRouter([
  {
    element: <AppLayout />,
    // first load straight onto a lazy route (/review, /audit): render nothing until its chunk arrives
    HydrateFallback: RouteLoading,
    children: [
      { index: true, element: <HomePage /> },
      {
        path: "review",
        lazy: async () => ({
          Component: (await import("@/pages/review-page")).ReviewPage,
        }),
      },
      {
        path: "audit",
        lazy: async () => ({
          Component: (await import("@/pages/audit-page")).AuditPage,
        }),
      },
      ...platformRoutes,
      { path: "*", element: <NotFoundPage /> },
    ],
  },
]);
