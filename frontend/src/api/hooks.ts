// TanStack Query hooks over api.*: polling for live state, mutations that write the fresh order into the cache.
import {
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import { useEffect } from "react";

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
  orders: ["orders"] as const,
  order: (id: string) => ["order", id] as const,
  mandate: (id: string) => ["mandate", id] as const,
  compare: (query: string, maxPrice?: number) =>
    ["compare", query, maxPrice ?? null] as const,
  audit: (orderId?: string) => ["audit", orderId ?? "all"] as const,
  steps: (sessionId: string) => ["steps", sessionId] as const,
  bundle: (id: string) => ["bundle", id] as const,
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

// --- queries -----------------------------------------------------------------------

export function useHealth() {
  return useQuery({
    queryKey: qk.health,
    queryFn: api.health,
    refetchInterval: 10_000,
    retry: false,
  });
}

export function useOrders() {
  return useQuery({
    queryKey: qk.orders,
    queryFn: api.orders,
    refetchInterval: POLL_LIST_MS,
  });
}

/** One order, polled every 2 s until it settles. */
export function useOrder(orderId: string | null | undefined) {
  return useQuery({
    queryKey: qk.order(orderId ?? ""),
    queryFn: () => api.order(orderId!),
    enabled: !!orderId,
    refetchInterval: (q) =>
      q.state.data && isSettled(q.state.data.state) ? false : POLL_ORDER_MS,
  });
}

/** The backend no longer knows this id (demo reset switched schema): drop it from the UI store. */
export function isNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

function useForgetOnNotFound(
  error: unknown,
  id: string | null,
  forget: (id: null) => void,
) {
  useEffect(() => {
    if (id && isNotFound(error)) forget(null);
  }, [error, id, forget]);
}

/** The order selected in the UI store, polled until it settles; cleared if the backend lost it. */
export function useCurrentOrder() {
  const id = useUi((s) => s.currentOrderId);
  const setOrder = useUi((s) => s.setOrder);
  const query = useOrder(id);
  useForgetOnNotFound(query.error, id, setOrder);
  return query;
}

/** The mandate selected in the UI store; cleared if the backend lost it. */
export function useCurrentMandate() {
  const id = useUi((s) => s.currentMandateId);
  const setMandate = useUi((s) => s.setMandate);
  const query = useMandate(id);
  useForgetOnNotFound(query.error, id, setMandate);
  return query;
}

export function useMandate(mandateId: string | null | undefined) {
  return useQuery({
    queryKey: qk.mandate(mandateId ?? ""),
    queryFn: () => api.getMandate(mandateId!),
    enabled: !!mandateId,
  });
}

export function useCompare(query: string, maxPrice?: number, enabled = true) {
  return useQuery({
    queryKey: qk.compare(query, maxPrice),
    queryFn: () => api.compare(query, maxPrice),
    enabled,
  });
}

export function useBundle(orderId: string | null | undefined) {
  return useQuery({
    queryKey: qk.bundle(orderId ?? ""),
    queryFn: () => api.bundle(orderId!),
    enabled: !!orderId,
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

/** Audit log, fetched incrementally (after_seq) every 2 s. */
export function useAudit(orderId?: string) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: qk.audit(orderId),
    queryFn: async () => {
      const prev = qc.getQueryData<AuditPage>(qk.audit(orderId));
      const afterSeq = prev?.entries.at(-1)?.seq ?? 0;
      return mergeAudit(prev, await api.audit({ orderId, afterSeq }));
    },
    refetchInterval: POLL_ORDER_MS,
  });
}

/** Re-hash the whole chain on demand (the "verify" button). Returns the full log. */
export function useVerifyAudit() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.audit({ full: true }),
    onSuccess: (page) => qc.setQueryData(qk.audit(), page),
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
export function useChatSteps(sessionId: string, active: boolean) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: qk.steps(sessionId),
    queryFn: async () => {
      const prev = qc.getQueryData<StepsPage>(qk.steps(sessionId));
      const firstOpen = prev?.steps.find((s) => s.status === "running")?.i;
      const since = firstOpen ?? prev?.next ?? 0;
      return mergeSteps(prev, await api.chatSteps(sessionId, since));
    },
    enabled: active,
    refetchInterval: active ? POLL_STEPS_MS : false,
    retry: false,
  });
}

// --- mutations ------------------------------------------------------------------------

function putOrder(qc: QueryClient, order: OrderView) {
  qc.setQueryData(qk.order(order.order_id), order);
  void qc.invalidateQueries({ queryKey: qk.orders });
  void qc.invalidateQueries({ queryKey: ["audit"] });
}

/** silent: skip the global error toast; the caller shows `error.message` inline (e.g. in a dialog). */
export type MutationOpts = { silent?: boolean };

/** Mutation on one order that returns the updated order. */
function useOrderMutation<V>(
  fn: (vars: V) => Promise<OrderView>,
  opts: MutationOpts = {},
) {
  const qc = useQueryClient();
  const setOrder = useUi((s) => s.setOrder);
  return useMutation({
    mutationFn: fn,
    meta: { silent: opts.silent },
    onSuccess: (order) => {
      putOrder(qc, order);
      setOrder(order.order_id);
    },
  });
}

export function useChat() {
  const qc = useQueryClient();
  const sessionId = useUi((s) => s.sessionId);
  const { setMandate, setOrder } = useUi.getState();
  return useMutation({
    mutationFn: (message: string) => api.chat(message, sessionId),
    onSuccess: (reply) => {
      if (reply.mandate_id) setMandate(reply.mandate_id);
      for (const e of reply.events) {
        if (
          e.type === "decision" &&
          "order_id" in e &&
          typeof e.order_id === "string"
        )
          setOrder(e.order_id);
      }
      void qc.invalidateQueries({ queryKey: qk.steps(sessionId) });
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
    onSuccess: (res) => putOrder(qc, res.order),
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
