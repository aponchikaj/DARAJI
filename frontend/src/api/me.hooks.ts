// TanStack Query hooks for the platform API. Keys start with ["me", <user id>] (or ["admin", <user id>])
// so one user's cache never shows to the next one on the same browser; public data uses ["merchants"].
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type MutateOptions,
  type QueryClient,
  type QueryKey,
} from "@tanstack/react-query";
import { useCallback, useState } from "react";

import { useAuth } from "@/features/auth/session";

import { adminApi, meApi, publicApi } from "./me";
import type {
  AddressInput,
  AddressPatch,
  ConsentKind,
  ContactInput,
  DisputeInput,
  DisputeStatus,
  MePatch,
  NotificationSetting,
  Page,
  PaymentMethodInput,
  ReviewInput,
  Role,
  TicketInput,
  TicketStatus,
  WatchInput,
} from "./me.schemas";
import type { OrderState } from "./schemas";

export const meKeys = {
  all: (uid: string) => ["me", uid] as const,
  profile: (uid: string) => ["me", uid, "profile"] as const,
  dashboard: (uid: string) => ["me", uid, "dashboard"] as const,
  orders: (uid: string, state = "") => ["me", uid, "orders", state] as const,
  mandates: (uid: string) => ["me", uid, "mandates"] as const,
  conversations: (uid: string) => ["me", uid, "conversations"] as const,
  addresses: (uid: string) => ["me", uid, "addresses"] as const,
  paymentMethods: (uid: string) => ["me", uid, "paymentMethods"] as const,
  notifications: (uid: string, unread = false) =>
    ["me", uid, "notifications", unread] as const,
  notificationSettings: (uid: string) =>
    ["me", uid, "notificationSettings"] as const,
  watchlist: (uid: string) => ["me", uid, "watchlist"] as const,
  disputes: (uid: string) => ["me", uid, "disputes"] as const,
  dispute: (uid: string, id: string) => ["me", uid, "dispute", id] as const,
  tickets: (uid: string) => ["me", uid, "tickets"] as const,
  ticket: (uid: string, id: string) => ["me", uid, "ticket", id] as const,
  consents: (uid: string) => ["me", uid, "consents"] as const,
  admin: (uid: string) => ["admin", uid] as const,
  adminTicket: (uid: string, id: string) =>
    ["admin", uid, "tickets", "detail", id] as const,
  adminUsers: (uid: string, q = "") => ["admin", uid, "users", q] as const,
  adminDisputes: (uid: string, status = "") =>
    ["admin", uid, "disputes", status] as const,
  adminTickets: (uid: string, status = "") =>
    ["admin", uid, "tickets", status] as const,
  merchants: ["merchants"] as const,
  merchant: (id: string) => ["merchants", id] as const,
};

/** Signed-in user id ("" when signed out: queries stay disabled). */
export function useUid(): string {
  return useAuth((s) => s.user?.id ?? "");
}

/** All items of an infinite cursor list, in order. */
export function flatItems<T>(pages: Page<T>[] | undefined): T[] {
  return pages?.flatMap((p) => p.items) ?? [];
}

const nextCursor = <T>(last: Page<T>) => last.next_cursor ?? undefined;

// --- mutations: what each one invalidates (pure, tested without React) ---------------------------

type Def<V, R> = {
  fn: (vars: V) => Promise<R>;
  keys: (uid: string, vars: V) => QueryKey[];
};
const def = <V, R>(
  fn: (vars: V) => Promise<R>,
  keys: (uid: string, vars: V) => QueryKey[],
): Def<V, R> => ({ fn, keys });
const k = meKeys;

export const mutations = {
  updateMe: def(
    (p: MePatch) => meApi.updateMe(p),
    (u) => [k.profile(u)],
  ),
  // claimed rows change every list and the summary
  claim: def(
    (sessionId: string) => meApi.claim(sessionId),
    (u) => [k.all(u)],
  ),
  requestDelete: def(
    () => meApi.requestDelete(),
    (u) => [k.profile(u)],
  ),
  setConsent: def(
    (v: { kind: ConsentKind; granted: boolean }) =>
      meApi.setConsent(v.kind, v.granted),
    (u) => [k.consents(u)],
  ),
  createAddress: def(
    (v: AddressInput) => meApi.createAddress(v),
    (u) => [k.addresses(u)],
  ),
  updateAddress: def(
    (v: { id: string; patch: AddressPatch }) =>
      meApi.updateAddress(v.id, v.patch),
    (u) => [k.addresses(u)],
  ),
  deleteAddress: def(
    (addressId: string) => meApi.deleteAddress(addressId),
    (u) => [k.addresses(u)],
  ),
  defaultAddress: def(
    (addressId: string) => meApi.defaultAddress(addressId),
    (u) => [k.addresses(u)],
  ),
  createPaymentMethod: def(
    (v: PaymentMethodInput) => meApi.createPaymentMethod(v),
    (u) => [k.paymentMethods(u)],
  ),
  deletePaymentMethod: def(
    (methodId: string) => meApi.deletePaymentMethod(methodId),
    (u) => [k.paymentMethods(u)],
  ),
  defaultPaymentMethod: def(
    (methodId: string) => meApi.defaultPaymentMethod(methodId),
    (u) => [k.paymentMethods(u)],
  ),
  readNotification: def(
    (notificationId: string) => meApi.readNotification(notificationId),
    (u) => [["me", u, "notifications"], k.dashboard(u)],
  ),
  readAllNotifications: def(
    () => meApi.readAllNotifications(),
    (u) => [["me", u, "notifications"], k.dashboard(u)],
  ),
  saveNotificationSettings: def(
    (items: NotificationSetting[]) => meApi.saveNotificationSettings(items),
    (u) => [k.notificationSettings(u)],
  ),
  addWatch: def(
    (v: WatchInput) => meApi.addWatch(v),
    (u) => [k.watchlist(u)],
  ),
  updateWatch: def(
    (v: { id: string; target_price: number | null }) =>
      meApi.updateWatch(v.id, { target_price: v.target_price }),
    (u) => [k.watchlist(u)],
  ),
  deleteWatch: def(
    (watchId: string) => meApi.deleteWatch(watchId),
    (u) => [k.watchlist(u)],
  ),
  openDispute: def(
    (v: DisputeInput) => meApi.openDispute(v),
    (u) => [k.disputes(u), k.dashboard(u)],
  ),
  cancelDispute: def(
    (disputeId: string) => meApi.cancelDispute(disputeId),
    (u, disputeId) => [k.disputes(u), k.dispute(u, disputeId), k.dashboard(u)],
  ),
  createTicket: def(
    (v: TicketInput) => meApi.createTicket(v),
    (u) => [k.tickets(u), k.dashboard(u)],
  ),
  postTicketMessage: def(
    (v: { id: string; body: string }) => meApi.postTicketMessage(v.id, v.body),
    (u, v) => [k.ticket(u, v.id), k.tickets(u)],
  ),
  closeTicket: def(
    (ticketId: string) => meApi.closeTicket(ticketId),
    (u, ticketId) => [k.ticket(u, ticketId), k.tickets(u), k.dashboard(u)],
  ),
  createReview: def(
    (v: ReviewInput) => meApi.createReview(v),
    () => [k.merchants],
  ),
  // an operator changing their own role: the profile (and with it the operator gate) changes too
  setRole: def(
    (v: { userId: string; role: Role }) => adminApi.setRole(v.userId, v.role),
    (u, v) =>
      v.userId === u
        ? [["admin", u, "users"], k.profile(u)]
        : [["admin", u, "users"]],
  ),
  setDisputeStatus: def(
    (v: { id: string; status: DisputeStatus; note: string }) =>
      adminApi.setDisputeStatus(v.id, v.status, v.note),
    (u) => [["admin", u, "disputes"]],
  ),
  adminTicketMessage: def(
    (v: { id: string; body: string }) =>
      adminApi.postTicketMessage(v.id, v.body),
    (u) => [["admin", u, "tickets"]],
  ),
  setTicketStatus: def(
    (v: { id: string; status: TicketStatus }) =>
      adminApi.setTicketStatus(v.id, v.status),
    (u) => [["admin", u, "tickets"]],
  ),
  hideReview: def(
    (reviewId: string) => adminApi.hideReview(reviewId),
    () => [k.merchants],
  ),
  contact: def(
    (v: ContactInput) => publicApi.contact(v),
    () => [],
  ),
};
export type MutationName = keyof typeof mutations;
type Vars<N extends MutationName> = Parameters<(typeof mutations)[N]["fn"]>[0];
type Res<N extends MutationName> = Awaited<
  ReturnType<(typeof mutations)[N]["fn"]>
>;

/** Invalidate everything a finished mutation touched. */
export function invalidateAfter<N extends MutationName>(
  qc: QueryClient,
  uid: string,
  name: N,
  vars: Vars<N>,
): Promise<unknown> {
  const keys = (mutations[name].keys as (u: string, v: Vars<N>) => QueryKey[])(
    uid,
    vars,
  );
  return Promise.all(
    keys.map((queryKey) => qc.invalidateQueries({ queryKey })),
  );
}

/**
 * Drops a second call with the same variables while the first is still running (double click, Enter
 * pressed twice): one ticket, one dispute, one address. Different variables still run side by side.
 */
export function inFlightGuard() {
  const running = new Set<string>();
  const keyOf = (vars: unknown) => JSON.stringify(vars ?? null);
  return {
    begin: (vars: unknown) => {
      const key = keyOf(vars);
      if (running.has(key)) return false;
      running.add(key);
      return true;
    },
    end: (vars: unknown) => void running.delete(keyOf(vars)),
  };
}

/** One mutation from the table; errors toast through the global MutationCache. */
export function useMeMutation<N extends MutationName>(name: N) {
  const qc = useQueryClient();
  const uid = useUid();
  const [guard] = useState(inFlightGuard);
  const m = useMutation<Res<N>, Error, Vars<N>>({
    mutationKey: ["platform", name],
    mutationFn: (vars) =>
      (mutations[name].fn as (v: Vars<N>) => Promise<Res<N>>)(vars).finally(
        () => guard.end(vars),
      ),
    onSuccess: (_r, vars) => invalidateAfter(qc, uid, name, vars),
  });
  const { mutate: run, mutateAsync: runAsync } = m;
  const mutate = useCallback(
    (vars: Vars<N>, opts?: MutateOptions<Res<N>, Error, Vars<N>>) => {
      if (guard.begin(vars)) run(vars, opts);
    },
    [guard, run],
  );
  const mutateAsync = useCallback(
    (vars: Vars<N>, opts?: MutateOptions<Res<N>, Error, Vars<N>>) => {
      guard.begin(vars); // awaited by the caller: never dropped, only recorded
      return runAsync(vars, opts);
    },
    [guard, runAsync],
  );
  return { ...m, mutate, mutateAsync };
}

// --- queries ---------------------------------------------------------------------------------

/** My profile. Read by the operator gate on every admin page: kept fresh for a minute (updateMe,
 *  requestDelete and a self setRole invalidate it). */
export function useMe() {
  const uid = useUid();
  return useQuery({
    queryKey: k.profile(uid),
    queryFn: meApi.me,
    enabled: !!uid,
    staleTime: 60_000,
  });
}

/** Operator role as the backend stores it (profiles.role). user_metadata.role is user-editable: never use it. */
export function useIsOperator(): boolean {
  return useMe().data?.role === "operator";
}

export function useDashboard() {
  const uid = useUid();
  return useQuery({
    queryKey: k.dashboard(uid),
    queryFn: meApi.dashboard,
    enabled: !!uid,
  });
}

export function useMyOrders(state: OrderState | "" = "") {
  const uid = useUid();
  return useInfiniteQuery({
    queryKey: k.orders(uid, state),
    queryFn: ({ pageParam }) => meApi.orders({ cursor: pageParam, state }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: nextCursor,
    enabled: !!uid,
  });
}

export function useMyMandates() {
  const uid = useUid();
  return useInfiniteQuery({
    queryKey: k.mandates(uid),
    queryFn: ({ pageParam }) => meApi.mandates({ cursor: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: nextCursor,
    enabled: !!uid,
  });
}

export function useConversations() {
  const uid = useUid();
  return useInfiniteQuery({
    queryKey: k.conversations(uid),
    queryFn: ({ pageParam }) => meApi.conversations({ cursor: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: nextCursor,
    enabled: !!uid,
  });
}

export function useAddresses() {
  const uid = useUid();
  return useQuery({
    queryKey: k.addresses(uid),
    queryFn: meApi.addresses,
    enabled: !!uid,
  });
}

export function usePaymentMethods() {
  const uid = useUid();
  return useQuery({
    queryKey: k.paymentMethods(uid),
    queryFn: meApi.paymentMethods,
    enabled: !!uid,
  });
}

export function useNotifications(unread = false) {
  const uid = useUid();
  return useInfiniteQuery({
    queryKey: k.notifications(uid, unread),
    queryFn: ({ pageParam }) =>
      meApi.notifications({ cursor: pageParam, unread }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: nextCursor,
    enabled: !!uid,
  });
}

export function useNotificationSettings() {
  const uid = useUid();
  return useQuery({
    queryKey: k.notificationSettings(uid),
    queryFn: meApi.notificationSettings,
    enabled: !!uid,
  });
}

export function useWatchlist() {
  const uid = useUid();
  return useQuery({
    queryKey: k.watchlist(uid),
    queryFn: meApi.watchlist,
    enabled: !!uid,
  });
}

export function useDisputes() {
  const uid = useUid();
  return useInfiniteQuery({
    queryKey: k.disputes(uid),
    queryFn: ({ pageParam }) => meApi.disputes({ cursor: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: nextCursor,
    enabled: !!uid,
  });
}

export function useDispute(disputeId: string) {
  const uid = useUid();
  return useQuery({
    queryKey: k.dispute(uid, disputeId),
    queryFn: () => meApi.dispute(disputeId),
    enabled: !!uid && !!disputeId,
  });
}

export function useTickets() {
  const uid = useUid();
  return useInfiniteQuery({
    queryKey: k.tickets(uid),
    queryFn: ({ pageParam }) => meApi.tickets({ cursor: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: nextCursor,
    enabled: !!uid,
  });
}

export function useTicket(ticketId: string) {
  const uid = useUid();
  return useQuery({
    queryKey: k.ticket(uid, ticketId),
    queryFn: () => meApi.ticket(ticketId),
    enabled: !!uid && !!ticketId,
  });
}

export function useMerchants() {
  return useQuery({ queryKey: k.merchants, queryFn: publicApi.merchants });
}

export function useMerchant(merchantId: string) {
  return useQuery({
    queryKey: k.merchant(merchantId),
    queryFn: () => publicApi.merchant(merchantId),
    enabled: !!merchantId,
  });
}

export function useAdminUsers(q = "") {
  const uid = useUid();
  return useInfiniteQuery({
    queryKey: k.adminUsers(uid, q),
    queryFn: ({ pageParam }) => adminApi.users({ cursor: pageParam, q }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: nextCursor,
    enabled: !!uid,
  });
}

export function useAdminDisputes(status: DisputeStatus | "" = "") {
  const uid = useUid();
  return useInfiniteQuery({
    queryKey: k.adminDisputes(uid, status),
    queryFn: ({ pageParam }) =>
      adminApi.disputes({ cursor: pageParam, status }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: nextCursor,
    enabled: !!uid,
  });
}

export function useAdminTickets(status: TicketStatus | "" = "") {
  const uid = useUid();
  return useInfiniteQuery({
    queryKey: k.adminTickets(uid, status),
    queryFn: ({ pageParam }) => adminApi.tickets({ cursor: pageParam, status }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: nextCursor,
    enabled: !!uid,
  });
}

export function useConsents() {
  const uid = useUid();
  return useQuery({
    queryKey: k.consents(uid),
    queryFn: meApi.consents,
    enabled: !!uid,
  });
}

export function useAdminTicket(ticketId: string, enabled = true) {
  const uid = useUid();
  return useQuery({
    queryKey: k.adminTicket(uid, ticketId),
    queryFn: () => adminApi.ticket(ticketId),
    enabled: !!uid && !!ticketId && enabled,
  });
}
