// TanStack Query hooks over api.*: polling for live state, mutations that write the fresh order into the cache.
import {
  keepPreviousData,
  onlineManager,
  useIsMutating,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import { useEffect } from "react";
import { toast } from "sonner";

import { addAgent, addUser } from "@/features/chat/transcript";
import { useLocaleStore } from "@/i18n";
import { useUi } from "@/store/ui";

import { ApiError } from "./client";
import { api } from "./endpoints";
import {
  TERMINAL_STATES,
  type AuditPage,
  type DemoTimer,
  type HumanAction,
  type MandateTermsInput,
  type OrderState,
  type OrderView,
  type StepsPage,
} from "./schemas";

export const POLL_ORDER_MS = 2_000;
export const POLL_LIST_MS = 3_000;
export const POLL_STEPS_MS = 1_000; // app.py: "the frontend polls once a second while POST /api/chat runs"

export const qk = {
  health: ["health"] as const,
  categories: ["categories"] as const,
  orders: ["orders"] as const,
  order: (id: string) => ["order", id] as const,
  mandate: (id: string) => ["mandate", id] as const,
  compare: (query: string, maxPrice?: number) =>
    ["compare", query, maxPrice ?? null] as const,
  audit: (orderId?: string) => ["audit", orderId ?? "all"] as const,
  steps: (sessionId: string) => ["steps", sessionId] as const,
  preferences: (sessionId: string) => ["preferences", sessionId] as const,
  chatCost: (sessionId: string) => ["chatCost", sessionId] as const,
  auditHead: ["auditHead"] as const,
  llmUsage: (hours: number) => ["llmUsage", hours] as const,
  productDetail: (merchantId: string, productId: string) =>
    ["productDetail", merchantId, productId] as const,
  promoDetail: (merchantId: string, promoId: string) =>
    ["promoDetail", merchantId, promoId] as const,
  chatHistory: (sessionId: string) => ["chatHistory", sessionId] as const,
  // version = the order's updated_at: a new one refetches; invalidating ["bundle", id] hits every version
  bundle: (id: string, version?: string | null) =>
    version ? (["bundle", id, version] as const) : (["bundle", id] as const),
  verify: (id: string) => ["verify", id] as const,
  inspection: (id: string) => ["inspection", id] as const,
  research: (
    merchantId: string,
    productId: string,
    mandateId?: string | null,
  ) => ["research", merchantId, productId, mandateId ?? null] as const,
};

/** States after which the order never changes again without a human starting something new. */
const SETTLED: ReadonlySet<OrderState> = new Set([
  ...TERMINAL_STATES,
  "DENIED",
  "PAYMENT_FAILED",
]);

export function isSettled(state: OrderState): boolean {
  return SETTLED.has(state);
}

/** Polled slower: these wait on a person (the buyer approving or receiving, an operator reviewing), and
 *  this tab's own actions write the new order into the cache anyway. */
const WAITING: ReadonlySet<OrderState> = new Set([
  "APPROVAL_PENDING",
  "HELD",
  "HUMAN_REVIEW",
]);
export const POLL_ORDER_WAITING_MS = 5_000;

/** Poll interval for one order: 2 s while the machine works, 5 s while it waits on a person, off once settled. */
export function orderPollMs(state: OrderState | undefined): number | false {
  if (!state) return POLL_ORDER_MS;
  if (isSettled(state)) return false;
  return WAITING.has(state) ? POLL_ORDER_WAITING_MS : POLL_ORDER_MS;
}

/** The backend no longer knows this id (demo reset switched schema). */
export function isNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

/** The id now names a different object than the one we stamped (demo reset restarted the sequences). */
export function isStale(
  stamp: string | null,
  createdAt: string | undefined,
): boolean {
  return !!stamp && !!createdAt && stamp !== createdAt;
}

/**
 * An incremental audit page (fetched with after_seq = our last seq - 1) must start with our last
 * entry, same hash. If it does not, the backend switched schema (demo reset) and we start over.
 */
export function auditContinues(
  prev: AuditPage | undefined,
  page: AuditPage,
): boolean {
  const last = prev?.entries.at(-1);
  if (!last) return true;
  const first = page.entries[0];
  return !!first && first.seq === last.seq && first.hash === last.hash;
}

type OrderRef = Pick<OrderView, "order_id" | "state">;

/** Switch the UI to `next`, unless a denial would hide an order whose money is still in flight. */
export function shouldFollow(
  current: OrderRef | undefined,
  next: OrderRef,
): boolean {
  if (!current || current.order_id === next.order_id) return true;
  return !(next.state === "DENIED" && !isSettled(current.state));
}

/**
 * Health doubles as the liveness probe: while it fails, TanStack Query is told the app is offline, so
 * every other poll (and its retries) pauses instead of hammering a stopped backend; the next good
 * health answer resumes them (refetchOnReconnect). Health itself runs with networkMode "always".
 */
export async function healthProbe() {
  try {
    const h = await api.health();
    onlineManager.setOnline(true);
    return h;
  } catch (e) {
    onlineManager.setOnline(false);
    throw e;
  }
}

// --- queries -----------------------------------------------------------------------

export function useHealth() {
  return useQuery({
    queryKey: qk.health,
    queryFn: healthProbe,
    refetchInterval: 10_000,
    retry: false,
    networkMode: "always",
  });
}

export function useOrders() {
  return useQuery({
    queryKey: qk.orders,
    queryFn: api.orders,
    refetchInterval: POLL_LIST_MS,
  });
}

/** One order, polled (orderPollMs) until it settles. */
export function useOrder(orderId: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: qk.order(orderId ?? ""),
    queryFn: () => api.order(orderId!),
    enabled: !!orderId && enabled,
    refetchInterval: (q) => orderPollMs(q.state.data?.state),
  });
}

export function useMandate(mandateId: string | null | undefined) {
  return useQuery({
    queryKey: qk.mandate(mandateId ?? ""),
    queryFn: () => api.getMandate(mandateId!),
    enabled: !!mandateId,
  });
}

/** Drop the stored id when the backend lost it (404) or reused it for a new object (stamp changed). */
function useForgetStale(
  id: string | null,
  error: unknown,
  createdAt: string | undefined,
  stamp: string | null,
  setStamp: (createdAt: string) => void,
  forget: (id: null) => void,
) {
  useEffect(() => {
    if (!id) return;
    if (isNotFound(error) || isStale(stamp, createdAt)) forget(null);
    else if (createdAt && !stamp) setStamp(createdAt);
  }, [id, error, createdAt, stamp, setStamp, forget]);
}

/**
 * The order selected in the UI store, polled until it settles; cleared when stale.
 * enabled=false reads the cache only (the header demo toolbar while closed must not poll on every page).
 */
export function useCurrentOrder(enabled = true) {
  const id = useUi((s) => s.currentOrderId);
  const stamp = useUi((s) => s.orderStamp);
  const setOrder = useUi((s) => s.setOrder);
  const stampOrder = useUi((s) => s.stampOrder);
  const query = useOrder(id, enabled);
  useForgetStale(
    id,
    query.error,
    query.data?.created_at,
    stamp,
    stampOrder,
    setOrder,
  );
  return query;
}

/** The mandate selected in the UI store; cleared when stale. */
export function useCurrentMandate() {
  const id = useUi((s) => s.currentMandateId);
  const stamp = useUi((s) => s.mandateStamp);
  const setMandate = useUi((s) => s.setMandate);
  const stampMandate = useUi((s) => s.stampMandate);
  const query = useMandate(id);
  useForgetStale(
    id,
    query.error,
    query.data?.created_at,
    stamp,
    stampMandate,
    setMandate,
  );
  return query;
}

/** The catalog categories (they change only when the shops' data files do). */
export function useCategories() {
  return useQuery({
    queryKey: qk.categories,
    queryFn: api.categories,
    staleTime: 10 * 60_000,
    retry: 1,
  });
}

export function useCompare(query: string, maxPrice?: number, enabled = true) {
  return useQuery({
    queryKey: qk.compare(query, maxPrice),
    queryFn: () => api.compare(query, maxPrice),
    enabled,
  });
}

/** Evidence bundle; pass the order's updated_at so a state change seen by a poll refetches it. */
export function useBundle(
  orderId: string | null | undefined,
  version?: string | null,
) {
  return useQuery({
    queryKey: qk.bundle(orderId ?? "", version),
    queryFn: () => api.bundle(orderId!),
    enabled: !!orderId,
    placeholderData: keepPreviousData, // same order, newer version: keep the old bundle on screen
  });
}

/** Evidence chain check: runs only when the operator clicks (call refetch), never polls. */
export function useVerifyEvidence(orderId: string) {
  return useQuery({
    queryKey: qk.verify(orderId),
    queryFn: () => api.verifyEvidence(orderId),
    enabled: false,
    retry: false,
  });
}

/** Latest inspector verdict meta (sample agreement, backup model) for one order. */
export function useInspection(
  orderId: string | null | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: qk.inspection(orderId ?? ""),
    queryFn: () => api.inspection(orderId!),
    enabled: !!orderId && enabled,
    retry: false,
  });
}

/** Cross-shop research for one product; fetched once per product while the dialog is open. */
export function useProductResearch(
  item: { merchantId: string; productId: string } | null,
  mandateId?: string | null,
) {
  return useQuery({
    queryKey: qk.research(
      item?.merchantId ?? "",
      item?.productId ?? "",
      mandateId,
    ),
    queryFn: () => api.research(item!.merchantId, item!.productId, mandateId),
    enabled: !!item,
    staleTime: 60_000,
    retry: false,
  });
}

/** Merge a page fetched with after_seq into what we already hold. */
export function mergeAudit(
  prev: AuditPage | undefined,
  next: AuditPage,
): AuditPage {
  if (!prev) return next;
  const seen = new Set(prev.entries.map((e) => e.seq));
  return {
    ...next,
    entries: [...prev.entries, ...next.entries.filter((e) => !seen.has(e.seq))],
  };
}

/** Audit log, fetched incrementally every 2 s; starts over when the backend switched schema. */
export function useAudit(orderId?: string) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: qk.audit(orderId),
    queryFn: async () => {
      const prev = qc.getQueryData<AuditPage>(qk.audit(orderId));
      const last = prev?.entries.at(-1);
      const page = await api.audit({
        orderId,
        afterSeq: last ? last.seq - 1 : 0,
      });
      if (!auditContinues(prev, page)) return api.audit({ orderId });
      return mergeAudit(prev, page);
    },
    refetchInterval: POLL_ORDER_MS,
  });
}

/**
 * Re-hash the whole chain from the first entry (the "verify" button). The polled chain_ok only
 * checks entries added since the last check; this re-reads everything. The result is shown on its
 * own and does not replace the polled list (the response is capped at 500 entries).
 */
export function useVerifyAudit() {
  return useMutation({
    mutationFn: async () => {
      const page = await api.audit({ full: true });
      return {
        chainOk: page.chain_ok,
        brokenAt: page.broken_at,
        at: new Date(),
      };
    },
  });
}

export function mergeSteps(
  prev: StepsPage | undefined,
  next: StepsPage,
): StepsPage {
  if (!prev) return next;
  const seen = new Set(prev.steps.map((s) => s.i));
  const steps = prev.steps.map((s) => next.steps.find((n) => n.i === s.i) ?? s); // running -> done
  return {
    ...next,
    steps: [...steps, ...next.steps.filter((s) => !seen.has(s.i))],
  };
}

/**
 * Live agent steps while the chat request runs. Re-fetches from the first step that was still
 * running, so steps that finish later are updated in place.
 */
export function useChatSteps(sessionId: string, active: boolean, poll = true) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: qk.steps(sessionId),
    queryFn: async () => {
      const prev = qc.getQueryData<StepsPage>(qk.steps(sessionId));
      const firstOpen = prev?.steps.find((s) => s.status === "running")?.i;
      const since = firstOpen ?? prev?.next ?? 0;
      return mergeSteps(prev, await api.chatSteps(sessionId, since));
    },
    // poll=false: SSE (useChatEvents) writes this cache entry instead
    enabled: active && poll,
    refetchInterval: active && poll ? POLL_STEPS_MS : false,
    retry: false,
  });
}

export const POLL_AUDIT_HEAD_MS = 10_000;
/** LLM usage is a 24 h aggregate: a 10 s poll mostly re-read the same numbers. */
export const POLL_LLM_USAGE_MS = 30_000;

/** AI-25: what the agent remembers for this chat (allowlisted keys only). */
export function usePreferences(sessionId: string, enabled = true) {
  return useQuery({
    queryKey: qk.preferences(sessionId),
    queryFn: () => api.preferences(sessionId),
    enabled,
    retry: false,
  });
}

/** Forget one remembered preference, then re-read the list. */
export function useDeletePreference(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (key: string) => api.deletePreference(sessionId, key),
    onSettled: () =>
      qc.invalidateQueries({ queryKey: qk.preferences(sessionId) }),
  });
}

/** AI-70: this chat's LLM calls and estimated cost; re-read after every reply. */
export function useChatCost(sessionId: string, enabled = true) {
  return useQuery({
    queryKey: qk.chatCost(sessionId),
    queryFn: () => api.chatCost(sessionId),
    enabled,
    retry: false,
  });
}

/** AI-70: LLM usage over the last `hours`, refreshed every 30 s on the audit page. */
export function useLlmUsage(hours = 24) {
  return useQuery({
    queryKey: qk.llmUsage(hours),
    queryFn: () => api.llmUsage(hours),
    refetchInterval: POLL_LLM_USAGE_MS,
  });
}

/** Audit chain head and newest signed checkpoint, every 10 s. */
export function useAuditHead() {
  return useQuery({
    queryKey: qk.auditHead,
    queryFn: () => api.auditHead(),
    refetchInterval: POLL_AUDIT_HEAD_MS,
  });
}

/** AI-72: sanitized product detail for the comparison popover (fetched when opened). */
export function useProductDetail(
  merchantId: string,
  productId: string,
  enabled: boolean,
) {
  return useQuery({
    queryKey: qk.productDetail(merchantId, productId),
    queryFn: () => api.productDetail(merchantId, productId),
    enabled,
    staleTime: 60_000,
  });
}

export function usePromoDetail(
  merchantId: string,
  promoId: string | null | undefined,
  enabled: boolean,
) {
  return useQuery({
    queryKey: qk.promoDetail(merchantId, promoId ?? ""),
    queryFn: () => api.promoDetail(merchantId, promoId ?? ""),
    enabled: enabled && !!promoId,
    staleTime: 60_000,
  });
}

export const POLL_HISTORY_BUSY_MS = 2_000;

/**
 * AI-68: the server's transcript of this chat, fetched once per session (503 in mock mode: ignored).
 * While the server says a turn is still running (page reloaded mid-turn) it is re-read every 2 s until
 * the reply lands.
 */
export function useChatHistory(sessionId: string, enabled = true) {
  return useQuery({
    queryKey: qk.chatHistory(sessionId),
    queryFn: () => api.chatHistory(sessionId),
    enabled,
    staleTime: Infinity,
    retry: false,
    refetchInterval: (q) =>
      enabled && q.state.data?.busy ? POLL_HISTORY_BUSY_MS : false,
  });
}

// --- mutations ------------------------------------------------------------------------

/** AI-68: forget this chat on the server, then start a new session (new id, empty transcript). */
export function useChatReset() {
  const qc = useQueryClient();
  const sessionId = useUi((s) => s.sessionId);
  const resetSession = useUi((s) => s.resetSession);
  return useMutation({
    mutationFn: () => api.chatReset(sessionId),
    onSuccess: () => {
      qc.removeQueries({ queryKey: qk.chatHistory(sessionId) });
      qc.removeQueries({ queryKey: qk.steps(sessionId) });
      resetSession();
    },
  });
}

/** Write a mutation result into the cache; an in-flight poll started before it must not overwrite it. */
export async function putOrder(qc: QueryClient, order: OrderView) {
  await qc.cancelQueries({ queryKey: qk.order(order.order_id) });
  qc.setQueryData(qk.order(order.order_id), order);
  void qc.invalidateQueries({ queryKey: qk.orders });
  void qc.invalidateQueries({ queryKey: qk.bundle(order.order_id) });
  void qc.invalidateQueries({ queryKey: ["audit"] });
  // the operator-run evidence check described the order before this change (amounts, receipts):
  // drop it so the panel asks for a new run instead of showing a stale "all checks pass"
  qc.removeQueries({ queryKey: qk.verify(order.order_id) });
}

function currentOrder(qc: QueryClient): OrderView | undefined {
  const id = useUi.getState().currentOrderId;
  return id ? qc.getQueryData<OrderView>(qk.order(id)) : undefined;
}

/** Make `order` the current one, unless a denial would hide an order whose money is still held. */
function follow(qc: QueryClient, order: OrderView) {
  if (shouldFollow(currentOrder(qc), order))
    useUi.getState().setOrder(order.order_id);
  else toast.error(order.decision?.reasons_ka.join(" ") || order.order_id);
}

/** silent: skip the global error toast; the caller shows `error.message` inline (e.g. in a dialog). */
export type MutationOpts = { silent?: boolean };

/** Mutation on one order that returns the updated order. */
function useOrderMutation<V>(
  fn: (vars: V) => Promise<OrderView>,
  opts: MutationOpts = {},
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    meta: { silent: opts.silent },
    onSuccess: async (order) => {
      await putOrder(qc, order);
      follow(qc, order);
    },
  });
}

/**
 * The page is being unloaded (reload, TBC redirect, tab close). The browser then aborts the pending
 * POST /api/chat, but the server keeps running the turn: that abort must not be written into the
 * persisted transcript as "could not connect" (after the reload the history fetch picks up the reply).
 */
let leaving = false;
export const pageLeaving = () => leaving;
export function setPageLeaving(value: boolean) {
  leaving = value;
}
if (typeof window !== "undefined") {
  window.addEventListener("beforeunload", () => setPageLeaving(true));
  window.addEventListener("pagehide", () => setPageLeaving(true));
  window.addEventListener("pageshow", () => setPageLeaving(false)); // back from the bfcache
}

/** What a failed chat request adds to the transcript; null = nothing (aborted by leaving the page). */
export function chatErrorTurn(error: Error, leavingPage = pageLeaving()) {
  if (leavingPage && error instanceof ApiError && error.kind === "network")
    return null;
  return {
    reply: error.message,
    events: [],
    error: true,
    retryable: chatErrorRetryable(error),
  };
}

export const chatKey = (sessionId: string) => ["chat", sessionId] as const;

/** A chat turn of this session is running somewhere in the app (chat panel, research card). */
export function useChatBusy(): boolean {
  const sessionId = useUi((s) => s.sessionId);
  return useIsMutating({ mutationKey: chatKey(sessionId) }) > 0;
}

/**
 * A failed POST /api/chat may pass on a second try: a dropped connection, a 5xx, or a 429 rate limit
 * (Retry-After seconds later). Other 4xx will not.
 */
export function chatErrorRetryable(error: Error): boolean {
  if (!(error instanceof ApiError)) return true;
  if (error.kind === "network" || error.status === 429) return true;
  return error.status >= 500;
}

/**
 * Send a chat message. The transcript lives in the UI store and is appended here (not in a
 * component callback), so a reply that arrives after navigating away is not lost.
 */
export function useChat() {
  const qc = useQueryClient();
  const sessionId = useUi((s) => s.sessionId);
  return useMutation({
    mutationKey: chatKey(sessionId),
    meta: { silent: true }, // the error lands in the transcript
    mutationFn: (message: string) =>
      api.chat(message, sessionId, useLocaleStore.getState().locale),
    onMutate: (message) =>
      useUi.getState().setTurns((t) => addUser(t, message)),
    onError: (error) => {
      const turn = chatErrorTurn(error);
      if (turn) useUi.getState().setTurns((t) => addAgent(t, turn));
    },
    onSuccess: (reply) => {
      const { setMandate, setOrder, setTurns } = useUi.getState();
      setTurns((t) => addAgent(t, reply));
      if (reply.mandate_id) setMandate(reply.mandate_id);
      for (const e of reply.events) {
        if (e.type !== "decision" || !("order_id" in e) || !("state" in e))
          continue;
        const next = e as unknown as OrderRef;
        if (shouldFollow(currentOrder(qc), next)) setOrder(next.order_id);
      }
      void qc.invalidateQueries({ queryKey: qk.steps(sessionId) });
      void qc.invalidateQueries({ queryKey: qk.chatCost(sessionId) });
      if (reply.events.some((e) => e.type === "preference_saved"))
        void qc.invalidateQueries({ queryKey: qk.preferences(sessionId) });
      void qc.invalidateQueries({ queryKey: qk.orders });
      void qc.invalidateQueries({ queryKey: ["audit"] });
    },
  });
}

export function useCreateMandate() {
  const qc = useQueryClient();
  const setMandate = useUi((s) => s.setMandate);
  return useMutation({
    mutationFn: (terms: MandateTermsInput) => api.createMandate(terms),
    onSuccess: (m) => {
      qc.setQueryData(qk.mandate(m.mandate_id), m);
      setMandate(m.mandate_id);
    },
  });
}

export function useConfirmMandate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { mandateId: string; terms?: MandateTermsInput }) =>
      api.confirmMandate(v.mandateId, v.terms),
    onSuccess: (m) => {
      qc.setQueryData(qk.mandate(m.mandate_id), m);
      void qc.invalidateQueries({ queryKey: ["audit"] });
    },
  });
}

export const usePurchase = (opts?: MutationOpts) =>
  useOrderMutation(
    (v: { mandateId: string; merchantId: string; productId: string }) =>
      api.purchase(v.mandateId, v.merchantId, v.productId),
    opts,
  );
export const useApprove = (opts?: MutationOpts) =>
  useOrderMutation((orderId: string) => api.approve(orderId), opts);
export const useDeny = (opts?: MutationOpts) =>
  useOrderMutation((orderId: string) => api.deny(orderId), opts);
export const useRefreshPayment = (opts?: MutationOpts) =>
  useOrderMutation((orderId: string) => api.refresh(orderId), opts);
export const useConfirmOk = (opts?: MutationOpts) =>
  useOrderMutation((orderId: string) => api.confirmOk(orderId), opts);
export const useAnswerOffer = (opts?: MutationOpts) =>
  useOrderMutation(
    (v: { orderId: string; accept: boolean }) =>
      api.answerOffer(v.orderId, v.accept),
    opts,
  );
export const useHumanDecision = (opts?: MutationOpts) =>
  useOrderMutation(
    (v: { orderId: string; action: HumanAction; amount?: number }) =>
      api.humanDecision(v.orderId, v.action, v.amount),
    opts,
  );
export const useDemoDeliver = (opts?: MutationOpts) =>
  useOrderMutation(
    (v: { orderId: string; damaged?: boolean }) =>
      api.demoDeliver(v.orderId, v.damaged),
    opts,
  );
export const useFastForward = (opts?: MutationOpts) =>
  useOrderMutation(
    (v: { orderId: string; timer: DemoTimer }) =>
      api.fastForward(v.orderId, v.timer),
    opts,
  );

/** Returns the verdict and settlement action as well as the order. */
export function useUploadPhotos() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { orderId: string; files: File[]; complaint?: string }) =>
      api.uploadPhotos(v.orderId, v.files, v.complaint),
    onSuccess: async (res) => {
      await putOrder(qc, res.order);
      void qc.invalidateQueries({
        queryKey: qk.inspection(res.order.order_id),
      });
    },
  });
}

/** Kill switch (rule K1): stop or resume every payment; the health poll shows the state. */
export function usePaymentsSwitch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ enabled, reason }: { enabled: boolean; reason?: string }) =>
      api.paymentsSwitch(enabled, reason),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.health }),
  });
}

/** New schema on the backend: drop every cached server object and start a new chat session. */
export function useDemoReset() {
  const qc = useQueryClient();
  const resetSession = useUi((s) => s.resetSession);
  return useMutation({
    mutationFn: api.demoReset,
    onSuccess: () => {
      resetSession();
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "health" });
      void qc.invalidateQueries();
    },
  });
}
