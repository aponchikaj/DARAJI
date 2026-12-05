import { describe, expect, it } from "vitest";

import {
  addressesFixture,
  adminUsersFixture,
  claimFixture,
  conversationsFixture,
  dashboardFixture,
  disputeFixture,
  mandatesPageFixture,
  meFixture,
  merchantDetailFixture,
  merchantFixture,
  merchantsFixture,
  notificationSettingsFixture,
  notificationsFixture,
  ordersPageFixture,
  paymentMethodFixture,
  paymentMethodsFixture,
  ticketFixture,
  ticketsFixture,
  watchlistFixture,
} from "./me.fixtures";
import {
  ADMIN_DISPUTE_STATUSES,
  AddressList,
  CONSENT_VERSION,
  Consents,
  AdminDisputeList,
  AdminTicketList,
  AdminUsersPage,
  ClaimResult,
  ConversationsPage,
  Dashboard,
  Dispute,
  DisputeList,
  MandatesPage,
  Me,
  MerchantDetail,
  MerchantList,
  NotificationSettings,
  NotificationsPage,
  Num,
  OrdersPage,
  PaymentMethod,
  PaymentMethodList,
  Ticket,
  TicketList,
  WatchList,
} from "./me.schemas";

describe("platform response schemas", () => {
  it("GET /api/me: numeric strings become numbers", () => {
    const me = Me.parse(meFixture);
    expect(me.default_max_amount).toBe(1500);
    expect(me.default_auto_refund_limit).toBeNull();
    expect(me.role).toBe("user");
  });

  it("GET /api/me rejects an unknown role", () =>
    expect(Me.safeParse({ ...meFixture, role: "admin" }).success).toBe(false));

  it("GET /api/me/dashboard", () => {
    const d = Dashboard.parse(dashboardFixture);
    expect(d.held_amount).toBe(189);
    expect(d.orders_by_state.CAPTURED).toBe(2);
  });

  it("POST /api/me/claim", () =>
    expect(ClaimResult.parse(claimFixture).chats).toBe(1));

  it("GET /api/me/orders is a cursor page of OrderView", () => {
    const p = OrdersPage.parse(ordersPageFixture);
    expect(p.items[0].order_id).toBe("ORD-1001");
    expect(p.next_cursor).toBe("c2");
  });

  it("GET /api/me/mandates", () =>
    expect(MandatesPage.parse(mandatesPageFixture).items[0].mandate_id).toBe(
      "MND-1001",
    ));

  it("GET /api/me/conversations accepts a bare array and a page", () => {
    const fromArray = ConversationsPage.parse(conversationsFixture);
    expect(fromArray.items).toHaveLength(2);
    expect(fromArray.next_cursor).toBeNull();
    const fromPage = ConversationsPage.parse({
      items: conversationsFixture,
      next_cursor: "x",
    });
    expect(fromPage.next_cursor).toBe("x");
  });

  it("addresses, payment methods, notifications, settings, watchlist", () => {
    expect(AddressList.parse(addressesFixture).items[0].is_default).toBe(true);
    expect(PaymentMethodList.parse(paymentMethodsFixture).items[0].last4).toBe(
      "4242",
    );
    expect(NotificationsPage.parse(notificationsFixture).items[0].kind).toBe(
      "approval_needed",
    );
    expect(
      NotificationSettings.parse(notificationSettingsFixture).items,
    ).toHaveLength(2);
    expect(WatchList.parse(watchlistFixture).items[0].target_price).toBe(170);
  });

  it("a payment method never carries more than 4 digits", () => {
    const pm = paymentMethodFixture;
    expect(
      PaymentMethod.safeParse({ ...pm, last4: "4242424242424242" }).success,
    ).toBe(false);
  });

  it("disputes and tickets (detail and list, me and admin)", () => {
    expect(Dispute.parse(disputeFixture).status).toBe("open");
    expect(
      DisputeList.parse({ items: [disputeFixture], next_cursor: null }).items,
    ).toHaveLength(1);
    expect(AdminDisputeList.parse([disputeFixture]).items).toHaveLength(1);
    expect(Ticket.parse(ticketFixture).messages?.[0].author_role).toBe("user");
    expect(TicketList.parse(ticketsFixture).items[0].messages).toBeUndefined();
    expect(AdminTicketList.parse(ticketsFixture).items).toHaveLength(1);
    expect(
      Dispute.safeParse({ ...disputeFixture, reason: "bored" }).success,
    ).toBe(false);
  });

  it("merchants (public)", () => {
    const list = MerchantList.parse(merchantsFixture);
    expect(list.items[0].rating_avg).toBe(4.5);
    const detail = MerchantDetail.parse(merchantDetailFixture);
    expect(detail.reviews[0].rating).toBe(5);
    expect(MerchantDetail.parse(merchantFixture).reviews).toEqual([]);
  });

  it("GET /api/admin/users", () =>
    expect(AdminUsersPage.parse(adminUsersFixture).items[0].role).toBe(
      "operator",
    ));

  it("Num refuses non-numeric strings", () => {
    expect(Num.safeParse("12.5").success).toBe(true);
    expect(Num.safeParse("12,5").success).toBe(false);
    expect(Num.safeParse("abc").success).toBe(false);
  });

  it("GET /api/me/consents", () => {
    const c = Consents.parse({
      items: [
        {
          kind: "terms",
          version: CONSENT_VERSION,
          granted: true,
          updated_at: "2026-12-06T10:00:00Z",
        },
      ],
    });
    expect(c.items[0].granted).toBe(true);
    expect(/^[A-Za-z0-9._-]{1,32}$/.test(CONSENT_VERSION)).toBe(true);
  });

  it("operators cannot set a dispute back to open or cancelled", () => {
    expect(ADMIN_DISPUTE_STATUSES).not.toContain("open");
    expect(ADMIN_DISPUTE_STATUSES).not.toContain("cancelled");
  });
});
