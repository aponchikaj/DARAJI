// Platform API (production-plan.md section 4), one function per route. /api/me* and the Bearer
// /api/admin/* routes send the Supabase access token; /api/merchants* and /api/contact are public.
// The backend verifies the token and reads the role from its own profiles table.
import { ApiError, request } from "./client";
import { freshToken } from "./token";
import {
  Ack,
  Address,
  AddressList,
  AdminDisputeList,
  AdminTicketList,
  AdminUsersPage,
  ClaimResult,
  Consent,
  Consents,
  CONSENT_VERSION,
  ConversationsPage,
  Dashboard,
  DataExport,
  Dispute,
  DisputeList,
  MandatesPage,
  Me,
  MerchantDetail,
  MerchantList,
  NotificationSettings,
  NotificationsPage,
  OrdersPage,
  PaymentMethod,
  PaymentMethodList,
  Ticket,
  TicketList,
  WatchItem,
  WatchList,
  type AddressInput,
  type AddressPatch,
  type ConsentKind,
  type ContactInput,
  type DisputeInput,
  type DisputeStatus,
  type MePatch,
  type NotificationSetting,
  type PaymentMethodInput,
  type ReviewInput,
  type Role,
  type TicketInput,
  type TicketStatus,
  type WatchInput,
} from "./me.schemas";
import type { OrderState } from "./schemas";
import type { z } from "zod";

const id = encodeURIComponent;
export const PAGE_SIZE = 20;

export { accessToken, freshToken } from "./token";

const signedOutError = () =>
  new ApiError("http", 401, "შესვლა საჭიროა", undefined, undefined, true);

/**
 * /api request with the current Bearer token. No session -> 401 without a network call. A 401 is
 * retried once with a refreshed token (the old one expired between the store read and the server);
 * a second 401 means signed out.
 */
export async function authed<S extends z.ZodType>(
  path: string,
  schema: S,
  init: Parameters<typeof request>[2] = {},
): Promise<z.infer<S>> {
  const token = await freshToken();
  if (!token) throw signedOutError();
  try {
    return await request(path, schema, { ...init, bearer: token });
  } catch (e) {
    if (!(e instanceof ApiError) || e.kind !== "http" || e.status !== 401)
      throw e;
    const next = await freshToken(true);
    if (!next || next === token) throw e;
    return request(path, schema, { ...init, bearer: next });
  }
}

export { authErrorKind } from "./client";

type Cursor = { cursor?: string };
const page = (c: Cursor = {}) => ({ cursor: c.cursor, limit: PAGE_SIZE });
const post = (json?: unknown) =>
  json === undefined
    ? { method: "POST" as const }
    : { method: "POST" as const, json };

export const meApi = {
  // account
  me: () => authed("/me", Me),
  updateMe: (patch: MePatch) =>
    authed("/me", Me, { method: "PATCH", json: patch }),
  dashboard: () => authed("/me/dashboard", Dashboard),
  claim: (sessionId: string) =>
    authed("/me/claim", ClaimResult, post({ session_id: sessionId })),
  orders: (opts: Cursor & { state?: OrderState | "" } = {}) =>
    authed("/me/orders", OrdersPage, {
      query: { ...page(opts), state: opts.state },
    }),
  mandates: (opts: Cursor = {}) =>
    authed("/me/mandates", MandatesPage, { query: page(opts) }),
  conversations: (opts: Cursor = {}) =>
    authed("/me/conversations", ConversationsPage, { query: page(opts) }),
  exportData: () => authed("/me/export", DataExport),
  requestDelete: () => authed("/me/delete", Ack, post()),

  // consents
  consents: () => authed("/me/consents", Consents),
  setConsent: (kind: ConsentKind, granted: boolean) =>
    authed("/me/consents", Consent, {
      method: "PUT",
      json: { kind, version: CONSENT_VERSION, granted },
    }),

  // addresses
  addresses: () => authed("/me/addresses", AddressList),
  createAddress: (input: AddressInput) =>
    authed("/me/addresses", Address, post(input)),
  updateAddress: (addressId: string, patch: AddressPatch) =>
    authed(`/me/addresses/${id(addressId)}`, Address, {
      method: "PATCH",
      json: patch,
    }),
  deleteAddress: (addressId: string) =>
    authed(`/me/addresses/${id(addressId)}`, Ack, { method: "DELETE" }),
  defaultAddress: (addressId: string) =>
    authed(`/me/addresses/${id(addressId)}/default`, Ack, post()),

  // payment methods: masked metadata only, never a card number
  paymentMethods: () => authed("/me/payment-methods", PaymentMethodList),
  createPaymentMethod: (input: PaymentMethodInput) =>
    authed("/me/payment-methods", PaymentMethod, post(input)),
  deletePaymentMethod: (methodId: string) =>
    authed(`/me/payment-methods/${id(methodId)}`, Ack, { method: "DELETE" }),
  defaultPaymentMethod: (methodId: string) =>
    authed(`/me/payment-methods/${id(methodId)}/default`, Ack, post()),

  // notifications
  notifications: (opts: Cursor & { unread?: boolean } = {}) =>
    authed("/me/notifications", NotificationsPage, {
      query: { ...page(opts), unread: opts.unread ? "true" : undefined },
    }),
  readNotification: (notificationId: string) =>
    authed(`/me/notifications/${id(notificationId)}/read`, Ack, post()),
  readAllNotifications: () => authed("/me/notifications/read-all", Ack, post()),
  notificationSettings: () =>
    authed("/me/notification-settings", NotificationSettings),
  saveNotificationSettings: (items: NotificationSetting[]) =>
    authed("/me/notification-settings", NotificationSettings, {
      method: "PUT",
      json: { items },
    }),

  // watchlist
  watchlist: () => authed("/me/watchlist", WatchList),
  addWatch: (input: WatchInput) =>
    authed("/me/watchlist", WatchItem, post(input)),
  updateWatch: (watchId: string, patch: { target_price: number | null }) =>
    authed(`/me/watchlist/${id(watchId)}`, WatchItem, {
      method: "PATCH",
      json: patch,
    }),
  deleteWatch: (watchId: string) =>
    authed(`/me/watchlist/${id(watchId)}`, Ack, { method: "DELETE" }),

  // disputes
  disputes: (opts: Cursor = {}) =>
    authed("/me/disputes", DisputeList, { query: page(opts) }),
  dispute: (disputeId: string) =>
    authed(`/me/disputes/${id(disputeId)}`, Dispute),
  openDispute: (input: DisputeInput) =>
    authed("/me/disputes", Dispute, post(input)),
  cancelDispute: (disputeId: string) =>
    authed(`/me/disputes/${id(disputeId)}/cancel`, Ack, post()),

  // support
  tickets: (opts: Cursor = {}) =>
    authed("/me/tickets", TicketList, { query: page(opts) }),
  ticket: (ticketId: string) => authed(`/me/tickets/${id(ticketId)}`, Ticket),
  createTicket: (input: TicketInput) =>
    authed("/me/tickets", Ticket, post(input)),
  postTicketMessage: (ticketId: string, body: string) =>
    authed(`/me/tickets/${id(ticketId)}/messages`, Ack, post({ body })),
  closeTicket: (ticketId: string) =>
    authed(`/me/tickets/${id(ticketId)}/close`, Ack, post()),

  // reviews
  createReview: (input: ReviewInput) => authed("/me/reviews", Ack, post(input)),
};

/** Public routes: no token. */
export const publicApi = {
  merchants: () => request("/merchants", MerchantList),
  merchant: (merchantId: string) =>
    request(`/merchants/${id(merchantId)}`, MerchantDetail),
  contact: (input: ContactInput) => request("/contact", Ack, post(input)),
};

/** Operator routes (role operator in profiles; the backend answers 403 otherwise). */
export const adminApi = {
  users: (opts: Cursor & { q?: string } = {}) =>
    authed("/admin/users", AdminUsersPage, {
      query: { ...page(opts), q: opts.q },
    }),
  setRole: (userId: string, role: Role) =>
    authed(`/admin/users/${id(userId)}/role`, Ack, post({ role })),
  disputes: (opts: Cursor & { status?: DisputeStatus | "" } = {}) =>
    authed("/admin/disputes", AdminDisputeList, {
      query: { ...page(opts), status: opts.status },
    }),
  setDisputeStatus: (disputeId: string, status: DisputeStatus, note: string) =>
    authed(
      `/admin/disputes/${id(disputeId)}/status`,
      Ack,
      post({ status, note }),
    ),
  tickets: (opts: Cursor & { status?: TicketStatus | "" } = {}) =>
    authed("/admin/tickets", AdminTicketList, {
      query: { ...page(opts), status: opts.status },
    }),
  ticket: (ticketId: string) =>
    authed(`/admin/tickets/${id(ticketId)}`, Ticket),
  postTicketMessage: (ticketId: string, body: string) =>
    authed(`/admin/tickets/${id(ticketId)}/messages`, Ack, post({ body })),
  setTicketStatus: (ticketId: string, status: TicketStatus) =>
    authed(`/admin/tickets/${id(ticketId)}/status`, Ack, post({ status })),
  hideReview: (reviewId: string) =>
    authed(`/admin/reviews/${id(reviewId)}/hide`, Ack, post()),
};
