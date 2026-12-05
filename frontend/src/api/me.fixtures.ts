// Sample platform API responses, shaped from production-plan.md section 4 (and the section 3 columns).
// Typed as schema inputs so a fixture that drifts from the schema fails the build.
import type { z } from "zod";

import { mandateFixture, orderFixture } from "./fixtures";
import type {
  AddressList,
  AdminUsersPage,
  ClaimResult,
  ConversationsPage,
  Dashboard,
  Dispute,
  Me,
  Merchant,
  MerchantDetail,
  MerchantList,
  NotificationSettings,
  NotificationsPage,
  OrdersPage,
  PaymentMethod,
  PaymentMethodList,
  Ticket,
  TicketList,
  WatchList,
  MandatesPage,
} from "./me.schemas";

type In<T extends z.ZodType> = z.input<T>;
const at = "2026-12-06T10:00:00+00:00";

export const meFixture: In<typeof Me> = {
  user_id: "3f1c2a4e-0000-4000-8000-000000000001",
  email: "nino@example.ge",
  full_name: "ნინო ბერიძე",
  phone: null,
  locale: "ka",
  role: "user",
  default_max_amount: "1500.00", // pydantic Decimal -> string
  default_auto_approve_limit: 300,
  default_auto_refund_limit: null,
  created_at: at,
};

export const dashboardFixture: In<typeof Dashboard> = {
  held_amount: "189.00",
  spent_this_month: 420.5,
  active_orders: 1,
  orders_by_state: { HELD: 1, CAPTURED: 2 },
  unread_notifications: 3,
  open_disputes: 0,
  open_tickets: 1,
};

export const claimFixture: In<typeof ClaimResult> = {
  mandates: 1,
  orders: 1,
  chats: 1,
};

export const ordersPageFixture: In<typeof OrdersPage> = {
  items: [orderFixture],
  next_cursor: "c2",
};

export const mandatesPageFixture: In<typeof MandatesPage> = {
  items: [mandateFixture],
  next_cursor: null,
};

/** The plan writes conversations as a bare array: ListOf accepts that too. */
export const conversationsFixture: In<typeof ConversationsPage> = [
  {
    session_id: "web-1a2b3c4d",
    title: "ყურსასმენები 300 ლარამდე",
    updated_at: at,
    message_count: 6,
  },
  { session_id: "web-5e6f7a8b", title: null, updated_at: at, message_count: 0 },
];

export const addressesFixture: In<typeof AddressList> = {
  items: [
    {
      id: "a1",
      label: "სახლი",
      recipient: "ნინო ბერიძე",
      phone: "+995 555 00 00 00",
      city: "თბილისი",
      line1: "რუსთაველის გამზ. 1",
      line2: null,
      postal_code: "0108",
      is_default: true,
      created_at: at,
    },
  ],
  next_cursor: null,
};

export const paymentMethodFixture: In<typeof PaymentMethod> = {
  id: "pm1",
  provider: "tbc",
  brand: "Visa",
  last4: "4242",
  exp_month: 4,
  exp_year: 2029,
  token_ref: null,
  is_default: true,
  created_at: at,
};

export const paymentMethodsFixture: In<typeof PaymentMethodList> = {
  items: [paymentMethodFixture],
  next_cursor: null,
};

export const notificationsFixture: In<typeof NotificationsPage> = {
  items: [
    {
      id: "n1",
      kind: "approval_needed",
      title: "საჭიროა დადასტურება",
      body: "შეკვეთა ORD-1001 ელოდება შენს თანხმობას.",
      order_id: "ORD-1001",
      link: null,
      read_at: null,
      created_at: at,
    },
  ],
  next_cursor: null,
};

export const notificationSettingsFixture: In<typeof NotificationSettings> = {
  items: [
    { kind: "order_update", channel: "in_app", enabled: true },
    { kind: "order_update", channel: "email", enabled: false },
  ],
};

export const watchlistFixture: In<typeof WatchList> = {
  items: [
    {
      id: "w1",
      merchant_id: "merchant_a",
      product_id: "A-101",
      title: "Sony WH-1000XM5",
      target_price: "170.00",
      last_price: 189,
      notified_at: null,
      created_at: at,
    },
  ],
  next_cursor: null,
};

export const disputeFixture: In<typeof Dispute> = {
  id: "d1",
  order_id: "ORD-1001",
  user_id: "3f1c2a4e-0000-4000-8000-000000000001",
  reason: "damaged",
  description: "ყუთი დაზიანებული მოვიდა.",
  status: "open",
  resolution_note: null,
  resolved_by: null,
  resolved_at: null,
  created_at: at,
  updated_at: at,
};

export const ticketFixture: In<typeof Ticket> = {
  id: "t1",
  subject: "გადახდა ვერ დავადასტურე",
  category: "payment",
  order_id: "ORD-1001",
  status: "waiting_support",
  priority: "normal",
  email: "nino@example.ge",
  created_at: at,
  updated_at: at,
  messages: [
    {
      id: "m1",
      ticket_id: "t1",
      author_user_id: null,
      author_role: "user",
      body: "გამარჯობა",
      created_at: at,
    },
  ],
};

export const ticketsFixture: In<typeof TicketList> = {
  items: [{ ...ticketFixture, messages: undefined }],
  next_cursor: null,
};

export const merchantFixture: In<typeof Merchant> = {
  merchant_id: "merchant_a",
  name: "TechShop Georgia",
  local: true,
  trust: {
    orders: 12,
    blocked_injections: 0,
    fake_discounts: 0,
    fake_stock: 0,
  },
  rating_avg: "4.50",
  rating_count: 2,
};

/** The plan writes merchants as a bare array. */
export const merchantsFixture: In<typeof MerchantList> = [merchantFixture];

export const merchantDetailFixture: In<typeof MerchantDetail> = {
  ...merchantFixture,
  reviews: [
    { id: "r1", rating: 5, comment: "სწრაფი მიწოდება", created_at: at },
  ],
};

export const adminUsersFixture: In<typeof AdminUsersPage> = {
  items: [
    {
      user_id: "3f1c2a4e-0000-4000-8000-000000000001",
      email: "nino@example.ge",
      full_name: "ნინო ბერიძე",
      role: "operator",
      created_at: at,
    },
  ],
  next_cursor: "u2",
};
