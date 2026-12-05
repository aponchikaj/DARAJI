// Platform pages (production-plan.md section 1 "New pages"), all lazy. app/router.tsx spreads
// `platformRoutes` into the layout's children. guard: "auth" = signed in (RequireAuth -> /login?next=),
// "operator" = RequireOperator (the backend still answers 403 to non-operators), null = public.
import { createElement, type ComponentType } from "react";
import type { RouteObject } from "react-router";

import { RequireAuth, RequireOperator } from "@/features/auth/guards";

export type Guard = "auth" | "operator" | null;
export type PlatformPage = {
  path: string;
  guard: Guard;
  load: () => Promise<ComponentType>;
};

export const PLATFORM_PAGES: PlatformPage[] = [
  // app (signed in)
  {
    path: "dashboard",
    guard: "auth",
    load: () =>
      import("@/pages/app/dashboard-page").then((m) => m.DashboardPage),
  },
  {
    path: "orders",
    guard: "auth",
    load: () => import("@/pages/app/orders-page").then((m) => m.OrdersPage),
  },
  {
    path: "orders/:id",
    guard: "auth",
    load: () =>
      import("@/pages/app/order-detail-page").then((m) => m.OrderDetailPage),
  },
  {
    path: "mandates",
    guard: "auth",
    load: () => import("@/pages/app/mandates-page").then((m) => m.MandatesPage),
  },
  {
    path: "conversations",
    guard: "auth",
    load: () =>
      import("@/pages/app/conversations-page").then((m) => m.ConversationsPage),
  },
  {
    path: "watchlist",
    guard: "auth",
    load: () =>
      import("@/pages/app/watchlist-page").then((m) => m.WatchlistPage),
  },
  {
    path: "notifications",
    guard: "auth",
    load: () =>
      import("@/pages/app/notifications-page").then((m) => m.NotificationsPage),
  },
  {
    path: "disputes",
    guard: "auth",
    load: () => import("@/pages/app/disputes-page").then((m) => m.DisputesPage),
  },
  {
    path: "disputes/:id",
    guard: "auth",
    load: () =>
      import("@/pages/app/dispute-detail-page").then(
        (m) => m.DisputeDetailPage,
      ),
  },
  {
    path: "support",
    guard: "auth",
    load: () => import("@/pages/app/support-page").then((m) => m.SupportPage),
  },
  {
    path: "support/new",
    guard: "auth",
    load: () =>
      import("@/pages/app/support-new-page").then((m) => m.SupportNewPage),
  },
  {
    path: "support/:id",
    guard: "auth",
    load: () =>
      import("@/pages/app/support-ticket-page").then(
        (m) => m.SupportTicketPage,
      ),
  },
  // auth + account: functional stand-ins (the design session owns these routes; when its own pages land in
  // router.tsx, delete these six entries and the matching lines in routes-platform.test.tsx)
  // auth (public)
  {
    path: "login",
    guard: null,
    load: () => import("@/pages/auth/auth-pages").then((m) => m.LoginPage),
  },
  {
    path: "signup",
    guard: null,
    load: () => import("@/pages/auth/auth-pages").then((m) => m.SignupPage),
  },
  {
    path: "forgot-password",
    guard: null,
    load: () =>
      import("@/pages/auth/auth-pages").then((m) => m.ForgotPasswordPage),
  },
  {
    path: "reset-password",
    guard: null,
    load: () =>
      import("@/pages/auth/auth-pages").then((m) => m.ResetPasswordPage),
  },
  // account (signed in)
  {
    path: "account",
    guard: "auth",
    load: () =>
      import("@/pages/account/account-page").then((m) => m.AccountPage),
  },
  {
    path: "account/settings",
    guard: "auth",
    load: () =>
      import("@/pages/account/account-page").then((m) => m.AccountPage),
  },
  {
    path: "account/addresses",
    guard: "auth",
    load: () =>
      import("@/pages/account/addresses-page").then((m) => m.AddressesPage),
  },
  {
    path: "account/payment-methods",
    guard: "auth",
    load: () =>
      import("@/pages/account/payment-methods-page").then(
        (m) => m.PaymentMethodsPage,
      ),
  },
  {
    path: "account/notifications",
    guard: "auth",
    load: () =>
      import("@/pages/account/notification-settings-page").then(
        (m) => m.NotificationSettingsPage,
      ),
  },
  {
    path: "account/privacy",
    guard: "auth",
    load: () =>
      import("@/pages/account/privacy-page").then((m) => m.PrivacyPage),
  },
  // public
  {
    path: "merchants",
    guard: null,
    load: () =>
      import("@/pages/public/merchants-page").then((m) => m.MerchantsPage),
  },
  {
    path: "merchants/:id",
    guard: null,
    load: () =>
      import("@/pages/public/merchant-detail-page").then(
        (m) => m.MerchantDetailPage,
      ),
  },
  {
    path: "pricing",
    guard: null,
    load: () =>
      import("@/pages/public/pricing-page").then((m) => m.PricingPage),
  },
  {
    path: "buyer-protection",
    guard: null,
    load: () =>
      import("@/pages/public/buyer-protection-page").then(
        (m) => m.BuyerProtectionPage,
      ),
  },
  {
    path: "help",
    guard: null,
    load: () => import("@/pages/public/help-page").then((m) => m.HelpPage),
  },
  {
    path: "contact",
    guard: null,
    load: () =>
      import("@/pages/public/contact-page").then((m) => m.ContactPage),
  },
  {
    path: "about",
    guard: null,
    load: () => import("@/pages/public/about-page").then((m) => m.AboutPage),
  },
  {
    path: "status",
    guard: null,
    load: () => import("@/pages/public/status-page").then((m) => m.StatusPage),
  },
  // operator
  {
    path: "admin/users",
    guard: "operator",
    load: () =>
      import("@/pages/admin/admin-users-page").then((m) => m.AdminUsersPage),
  },
  {
    path: "admin/disputes",
    guard: "operator",
    load: () =>
      import("@/pages/admin/admin-disputes-page").then(
        (m) => m.AdminDisputesPage,
      ),
  },
  {
    path: "admin/tickets",
    guard: "operator",
    load: () =>
      import("@/pages/admin/admin-tickets-page").then(
        (m) => m.AdminTicketsPage,
      ),
  },
];

/** The page wrapped in its guard. */
export function guarded(guard: Guard, Page: ComponentType): ComponentType {
  if (!guard) return Page;
  const Gate = guard === "operator" ? RequireOperator : RequireAuth;
  function Guarded() {
    return createElement(Gate, null, createElement(Page));
  }
  Guarded.displayName = `Guarded(${Page.displayName ?? Page.name})`;
  return Guarded;
}

export const platformRoutes: RouteObject[] = PLATFORM_PAGES.map((p) => ({
  path: p.path,
  handle: { guard: p.guard },
  lazy: async () => ({ Component: guarded(p.guard, await p.load()) }),
}));
