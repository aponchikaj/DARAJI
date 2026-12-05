// Zod schemas for the platform API (docs/plans/platform/production-plan.md section 4):
// /api/me*, /api/merchants*, /api/contact, /api/admin/{users,disputes,tickets,reviews}.
// Shapes the plan names exactly are strict on those fields; objects whose remaining columns come
// from the schema table (section 3) are loose so an extra backend field never breaks a screen.
import { z } from "zod";

import { OpenMandate, OrderView } from "./schemas";

// Postgres numeric comes back as a JSON number or, through pydantic Decimal, as a string ("12.50").
const NUMERIC = /^-?\d+(\.\d+)?$/;
export const Num = z.union([
  z.number(),
  z.string().regex(NUMERIC).transform(Number),
]);
const NumOrNull = Num.nullable();

/** One page of a cursor list: `{items, next_cursor}` (limit <= 100). */
export function Page<S extends z.ZodType>(item: S) {
  return z.object({ items: z.array(item), next_cursor: z.string().nullable() });
}
export type Page<T> = { items: T[]; next_cursor: string | null };

/** A list route the plan writes as `T[]`: accept a bare array too, normalized to one page. */
export function ListOf<S extends z.ZodType>(item: S) {
  return z.union([
    Page(item),
    z.array(item).transform((items) => ({ items, next_cursor: null })),
  ]);
}

// --- enums (schema section 3) ------------------------------------------------------------

export const LOCALES = ["ka", "en"] as const;
export const ROLES = ["user", "operator"] as const;
export const Role = z.enum(ROLES);
export type Role = z.infer<typeof Role>;

export const NOTIFICATION_KINDS = [
  "order_update",
  "approval_needed",
  "inspection_result",
  "dispute_update",
  "price_alert",
  "support_reply",
  "system",
] as const;
export const NotificationKind = z.enum(NOTIFICATION_KINDS);
export type NotificationKind = z.infer<typeof NotificationKind>;

export const CHANNELS = ["in_app", "email"] as const;
export const Channel = z.enum(CHANNELS);
export type Channel = z.infer<typeof Channel>;

export const DISPUTE_REASONS = [
  "not_delivered",
  "damaged",
  "wrong_item",
  "not_as_described",
  "other",
] as const;
export const DisputeReason = z.enum(DISPUTE_REASONS);
export type DisputeReason = z.infer<typeof DisputeReason>;

export const DISPUTE_STATUSES = [
  "open",
  "under_review",
  "resolved_refund",
  "resolved_partial",
  "resolved_capture",
  "rejected",
  "cancelled",
] as const;
export const DisputeStatus = z.enum(DISPUTE_STATUSES);
export type DisputeStatus = z.infer<typeof DisputeStatus>;

/** Order states in which a buyer may open a dispute (POST /api/me/disputes). */
export const DISPUTABLE_STATES = [
  "HELD",
  "INSPECTING",
  "HUMAN_REVIEW",
  "CAPTURED",
  "PARTIAL_CAPTURED",
] as const;
/** Order states in which a buyer may review the shop (POST /api/me/reviews). */
export const REVIEWABLE_STATES = ["CAPTURED", "PARTIAL_CAPTURED"] as const;

export const TICKET_CATEGORIES = [
  "order",
  "payment",
  "account",
  "bug",
  "other",
] as const;
export const TicketCategory = z.enum(TICKET_CATEGORIES);
export type TicketCategory = z.infer<typeof TicketCategory>;

export const TICKET_STATUSES = [
  "open",
  "waiting_user",
  "waiting_support",
  "closed",
] as const;
export const TicketStatus = z.enum(TICKET_STATUSES);
export type TicketStatus = z.infer<typeof TicketStatus>;

// --- account -------------------------------------------------------------------------------

export const Me = z.looseObject({
  user_id: z.string(),
  email: z.string().nullable(),
  full_name: z.string().nullable(),
  phone: z.string().nullable(),
  locale: z.enum(LOCALES),
  role: Role,
  default_max_amount: NumOrNull,
  default_auto_approve_limit: NumOrNull,
  default_auto_refund_limit: NumOrNull,
  created_at: z.string(),
});
export type Me = z.infer<typeof Me>;

export type MePatch = Partial<{
  full_name: string;
  phone: string;
  locale: "ka" | "en";
  default_max_amount: number;
  default_auto_approve_limit: number;
  default_auto_refund_limit: number;
}>;

export const Dashboard = z.object({
  held_amount: Num,
  spent_this_month: Num,
  active_orders: z.number().int(),
  orders_by_state: z.record(z.string(), z.number().int()),
  unread_notifications: z.number().int(),
  open_disputes: z.number().int(),
  open_tickets: z.number().int(),
});
export type Dashboard = z.infer<typeof Dashboard>;

export const ClaimResult = z.object({
  mandates: z.number().int(),
  orders: z.number().int(),
  chats: z.number().int(),
});
export type ClaimResult = z.infer<typeof ClaimResult>;

export const OrdersPage = Page(OrderView);
export const MandatesPage = ListOf(OpenMandate);

export const Conversation = z.looseObject({
  session_id: z.string(),
  title: z.string().nullable(),
  updated_at: z.string(),
  message_count: z.number().int(),
});
export type Conversation = z.infer<typeof Conversation>;
export const ConversationsPage = ListOf(Conversation);

/** GET /api/me/export: every row I own, as the backend groups it. */
export const DataExport = z.record(z.string(), z.unknown());

export const DataRequest = z.looseObject({
  id: z.string(),
  kind: z.enum(["export", "delete"]),
  status: z.enum(["pending", "done", "rejected"]),
  created_at: z.string(),
  done_at: z.string().nullish(),
});
export type DataRequest = z.infer<typeof DataRequest>;

// --- addresses and payment methods --------------------------------------------------------------

export const Address = z.looseObject({
  id: z.string(),
  label: z.string().nullable(),
  recipient: z.string(),
  phone: z.string().nullable(),
  city: z.string(),
  line1: z.string(),
  line2: z.string().nullable(),
  postal_code: z.string().nullable(),
  is_default: z.boolean(),
  created_at: z.string(),
});
export type Address = z.infer<typeof Address>;
export const AddressList = ListOf(Address);
export type AddressInput = {
  label?: string;
  recipient: string;
  phone?: string;
  city: string;
  line1: string;
  line2?: string;
  postal_code?: string;
};

/** PATCH body: null clears an optional field. */
export type AddressPatch = {
  [K in keyof AddressInput]?: AddressInput[K] | null;
};

export const PaymentMethod = z.looseObject({
  id: z.string(),
  provider: z.literal("tbc"),
  brand: z.string(),
  last4: z.string().regex(/^\d{4}$/),
  exp_month: z.number().int().min(1).max(12),
  exp_year: z.number().int(),
  is_default: z.boolean(),
  created_at: z.string(),
});
export type PaymentMethod = z.infer<typeof PaymentMethod>;
export const PaymentMethodList = ListOf(PaymentMethod);
export type PaymentMethodInput = {
  brand: string;
  last4: string;
  exp_month: number;
  exp_year: number;
};

// --- notifications -----------------------------------------------------------------------------

export const Notification = z.looseObject({
  id: z.string(),
  kind: NotificationKind,
  title: z.string(),
  body: z.string(),
  order_id: z.string().nullable(),
  link: z.string().nullable(),
  read_at: z.string().nullable(),
  created_at: z.string(),
});
export type Notification = z.infer<typeof Notification>;
export const NotificationsPage = Page(Notification);

export const NotificationSetting = z.object({
  kind: NotificationKind,
  channel: Channel,
  enabled: z.boolean(),
});
export type NotificationSetting = z.infer<typeof NotificationSetting>;
export const NotificationSettings = z.object({
  items: z.array(NotificationSetting),
});
export type NotificationSettings = z.infer<typeof NotificationSettings>;

// --- watchlist ---------------------------------------------------------------------------------

export const WatchItem = z.looseObject({
  id: z.string(),
  merchant_id: z.string(),
  product_id: z.string(),
  title: z.string(),
  target_price: NumOrNull,
  last_price: NumOrNull,
  notified_at: z.string().nullable(),
  created_at: z.string(),
});
export type WatchItem = z.infer<typeof WatchItem>;
export const WatchList = ListOf(WatchItem);
export type WatchInput = {
  merchant_id: string;
  product_id: string;
  target_price?: number | null;
};

// --- disputes ----------------------------------------------------------------------------------

export const Dispute = z.looseObject({
  id: z.string(),
  order_id: z.string(),
  reason: DisputeReason,
  description: z.string(),
  status: DisputeStatus,
  resolution_note: z.string().nullable(),
  resolved_at: z.string().nullable(),
  created_at: z.string(),
});
export type Dispute = z.infer<typeof Dispute>;
export const DisputeList = ListOf(Dispute);
export type DisputeInput = {
  order_id: string;
  reason: DisputeReason;
  description: string;
};

// --- support -----------------------------------------------------------------------------------

export const TicketMessage = z.looseObject({
  id: z.string(),
  author_role: z.enum(["user", "operator"]),
  body: z.string(),
  created_at: z.string(),
});
export type TicketMessage = z.infer<typeof TicketMessage>;

export const Ticket = z.looseObject({
  id: z.string(),
  subject: z.string(),
  category: TicketCategory,
  order_id: z.string().nullable(),
  status: TicketStatus,
  priority: z.string().nullish(),
  email: z.string().nullish(),
  created_at: z.string(),
  updated_at: z.string().nullish(),
  /** Present on GET /api/me/tickets/{id}; list rows may omit it. */
  messages: z.array(TicketMessage).optional(),
});
export type Ticket = z.infer<typeof Ticket>;
export const TicketList = ListOf(Ticket);
export type TicketInput = {
  subject: string;
  category: TicketCategory;
  body: string;
  order_id?: string;
};
export type ContactInput = { email: string; subject: string; body: string };

// --- merchants (public) ------------------------------------------------------------------------

export const MerchantTrust = z.object({
  orders: z.number().int(),
  blocked_injections: z.number().int(),
  fake_discounts: z.number().int(),
  fake_stock: z.number().int(),
});

export const Merchant = z.looseObject({
  merchant_id: z.string(),
  name: z.string(),
  local: z.boolean(),
  trust: MerchantTrust,
  rating_avg: NumOrNull,
  rating_count: z.number().int(),
});
export type Merchant = z.infer<typeof Merchant>;
export const MerchantList = ListOf(Merchant);

export const MerchantReview = z.looseObject({
  id: z.string(),
  rating: z.number().int().min(1).max(5),
  comment: z.string().nullable(),
  created_at: z.string(),
});
export type MerchantReview = z.infer<typeof MerchantReview>;

export const MerchantDetail = Merchant.extend({
  reviews: z.array(MerchantReview).default([]),
});
export type MerchantDetail = z.infer<typeof MerchantDetail>;
export type ReviewInput = {
  order_id: string;
  rating: number;
  comment?: string;
};

// --- operator ----------------------------------------------------------------------------------

export const AdminUser = z.looseObject({
  user_id: z.string(),
  email: z.string().nullable(),
  full_name: z.string().nullable(),
  role: Role,
  created_at: z.string(),
});
export type AdminUser = z.infer<typeof AdminUser>;
export const AdminUsersPage = Page(AdminUser);
export const AdminDisputeList = ListOf(Dispute);
export const AdminTicketList = ListOf(Ticket);

// --- consents (backend extra: GET/PUT /api/me/consents) -------------------------------------------

export const CONSENT_KINDS = ["terms", "privacy", "marketing"] as const;
export const ConsentKind = z.enum(CONSENT_KINDS);
export type ConsentKind = z.infer<typeof ConsentKind>;
/** Version string recorded with every consent change (backend pattern ^[A-Za-z0-9._-]{1,32}$). */
export const CONSENT_VERSION = "2026-12-06";

export const Consent = z.looseObject({
  kind: ConsentKind,
  version: z.string(),
  granted: z.boolean(),
  updated_at: z.string(),
});
export type Consent = z.infer<typeof Consent>;
export const Consents = z.object({ items: z.array(Consent) });

/** Statuses an operator may set (backend DisputeStatusIn: not open, not cancelled). */
export const ADMIN_DISPUTE_STATUSES = [
  "under_review",
  "resolved_refund",
  "resolved_partial",
  "resolved_capture",
  "rejected",
] as const;

/** Action routes whose body the plan does not fix (mark read, cancel, hide...): any JSON. */
export const Ack = z.unknown();
