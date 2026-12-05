// Link lists for the signed-in pages (shown on /dashboard; the header is the design session's).
import type { Dict } from "@/i18n";

export function appLinks(t: Dict) {
  const n = t.platform.nav;
  return [
    { to: "/orders", label: n.orders },
    { to: "/mandates", label: n.mandates },
    { to: "/conversations", label: n.conversations },
    { to: "/watchlist", label: n.watchlist },
    { to: "/notifications", label: n.notifications },
    { to: "/disputes", label: n.disputes },
    { to: "/support", label: n.support },
    { to: "/account/addresses", label: n.addresses },
    { to: "/account/payment-methods", label: n.paymentMethods },
    { to: "/account/notifications", label: n.notificationSettings },
    { to: "/account/privacy", label: n.privacy },
  ];
}

export function operatorLinks(t: Dict) {
  const n = t.platform.nav;
  return [
    { to: "/admin/users", label: n.adminUsers },
    { to: "/admin/disputes", label: n.adminDisputes },
    { to: "/admin/tickets", label: n.adminTickets },
  ];
}

export function publicLinks(t: Dict) {
  const n = t.platform.nav;
  return [
    { to: "/merchants", label: n.merchants },
    { to: "/pricing", label: n.pricing },
    { to: "/buyer-protection", label: n.buyerProtection },
    { to: "/help", label: n.help },
    { to: "/contact", label: n.contact },
    { to: "/about", label: n.about },
    { to: "/status", label: n.status },
  ];
}
