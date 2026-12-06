// Every orchestrator route the UI uses (backend/src/daraji_backend/orchestrator/app.py), one function each.
import { z } from "zod";

import { request } from "./client";
import { optionalAuth } from "./token";
import {
  AuditHead,
  AuditPage,
  CategoryList,
  ChatCost,
  ChatHistory,
  ChatReply,
  ChatResetResult,
  Comparison,
  DemoResetResult,
  EvidenceBundle,
  EvidenceVerification,
  Health,
  InspectionDetail,
  LlmUsage,
  OpenMandate,
  OrderView,
  PhotosResult,
  PreferenceDeleted,
  Preferences,
  ProductDetail,
  ProductResearch,
  PromoDetail,
  StepsPage,
  type DemoTimer,
  type HumanAction,
  type MandateTermsInput,
  PaymentsSwitch,
} from "./schemas";

const id = encodeURIComponent;

export const api = {
  health: () => request("/health", Health),

  // agent and mandate
  /** Signed in: the token links this chat (and its mandates, orders) to the user on the server. */
  chat: async (message: string, sessionId: string, lang: "ka" | "en" = "ka") =>
    request("/chat", ChatReply, {
      method: "POST",
      json: { session_id: sessionId, message, lang },
      headers: await optionalAuth(),
    }),
  chatSteps: (sessionId: string, since = 0) =>
    request(`/chat/${id(sessionId)}/steps`, StepsPage, { query: { since } }),
  /** The server's transcript of one chat (survives a backend restart, AI-20/AI-68). */
  chatHistory: (sessionId: string) =>
    request(`/chat/${id(sessionId)}`, ChatHistory),
  /** Forget one chat on the server (memory + DB row). 409 while the agent is working. */
  chatReset: (sessionId: string) =>
    request(`/chat/${id(sessionId)}/reset`, ChatResetResult, {
      method: "POST",
    }),
  /** AI-70: this chat's LLM calls and estimated USD. */
  chatCost: (sessionId: string) =>
    request(`/chat/${id(sessionId)}/cost`, ChatCost),
  /** AI-72: typed product fields; the description only when it passed the injection filter. */
  productDetail: (merchantId: string, productId: string) =>
    request(`/products/${id(merchantId)}/${id(productId)}`, ProductDetail),
  promoDetail: (merchantId: string, promoId: string) =>
    request(`/products/${id(merchantId)}/promo/${id(promoId)}`, PromoDetail),
  /** AI-25: what the agent remembers for this chat. */
  preferences: (sessionId: string) =>
    request(`/preferences/${id(sessionId)}`, Preferences),
  deletePreference: (sessionId: string, key: string) =>
    request(`/preferences/${id(sessionId)}/${id(key)}`, PreferenceDeleted, {
      method: "DELETE",
    }),
  /** Categories a mandate may allow: the union of the shops' catalogs, with fixed ka/en labels. */
  categories: () => request("/categories", CategoryList),
  compare: (query = "", maxPrice?: number) =>
    request("/products/compare", Comparison, {
      query: { query, max_price: maxPrice },
    }),
  /** The agent's cross-shop research for one product (local shops first, then the cheapest). */
  research: (
    merchantId: string,
    productId: string,
    mandateId?: string | null,
  ) =>
    request("/products/research", ProductResearch, {
      query: {
        merchant_id: merchantId,
        product_id: productId,
        mandate_id: mandateId ?? undefined,
      },
    }),
  getMandate: (mandateId: string) =>
    request(`/mandates/${id(mandateId)}`, OpenMandate),
  createMandate: async (terms: MandateTermsInput) =>
    request("/mandates", OpenMandate, {
      method: "POST",
      json: terms,
      headers: await optionalAuth(),
    }),
  /** Signs the mandate (draft -> active). Pass terms to change them before signing. */
  confirmMandate: (mandateId: string, terms?: MandateTermsInput) =>
    request(`/mandates/${id(mandateId)}/confirm`, OpenMandate, {
      method: "POST",
      json: { terms: terms ?? null },
    }),
  /** Buy without the LLM: reserve -> checkout -> request_purchase. 409 carries ApiError.step. */
  purchase: (mandateId: string, merchantId: string, productId: string) =>
    request("/purchase", OrderView, {
      method: "POST",
      json: {
        mandate_id: mandateId,
        merchant_id: merchantId,
        product_id: productId,
      },
    }),

  // orders
  orders: () => request("/orders", z.array(OrderView)),
  order: (orderId: string) => request(`/orders/${id(orderId)}`, OrderView),
  approve: (orderId: string) =>
    request(`/orders/${id(orderId)}/approve`, OrderView, { method: "POST" }),
  deny: (orderId: string) =>
    request(`/orders/${id(orderId)}/deny`, OrderView, { method: "POST" }),
  /** Re-read the TBC payment status now instead of waiting for the 5 s poll. */
  refresh: (orderId: string) =>
    request(`/orders/${id(orderId)}/refresh`, OrderView, { method: "POST" }),
  /** "All good": delivered item accepted -> full capture. */
  confirmOk: (orderId: string) =>
    request(`/orders/${id(orderId)}/confirm-ok`, OrderView, { method: "POST" }),
  uploadPhotos: (orderId: string, files: File[], complaint = "") => {
    const form = new FormData();
    for (const f of files) form.append("files", f);
    form.append("complaint", complaint);
    return request(`/orders/${id(orderId)}/photos`, PhotosResult, {
      method: "POST",
      body: form,
    });
  },
  answerOffer: (orderId: string, accept: boolean) =>
    request(`/orders/${id(orderId)}/offer`, OrderView, {
      method: "POST",
      json: { accept },
    }),
  humanDecision: (orderId: string, action: HumanAction, amount?: number) =>
    request(`/orders/${id(orderId)}/human`, OrderView, {
      method: "POST",
      json: { action, amount: amount ?? null },
    }),
  /** Latest inspector verdict with sample agreement and whether the backup model answered. */
  inspection: (orderId: string) =>
    request(`/orders/${id(orderId)}/inspection`, InspectionDetail),
  bundle: (orderId: string) =>
    request(`/orders/${id(orderId)}/bundle`, EvidenceBundle),
  /** Read-only per-link check of the AP2 evidence chain (signatures, hashes, amounts, TBC extra, audit). */
  verifyEvidence: (orderId: string) =>
    request(`/orders/${id(orderId)}/verify`, EvidenceVerification),

  // audit: poll with afterSeq = last seq seen; full = re-hash the whole chain (verify button)
  audit: (opts: { orderId?: string; afterSeq?: number; full?: boolean } = {}) =>
    request("/audit", AuditPage, {
      query: {
        order_id: opts.orderId,
        after_seq: opts.afterSeq || undefined,
        full: opts.full || undefined,
      },
    }),

  /** AI-70: LLM calls by provider/model/purpose over the last `hours` (cost is an estimate). */
  llmUsage: (hours = 24) =>
    request("/llm/usage", LlmUsage, { query: { hours } }),
  /** Chain head + newest signed checkpoint + anchor check. */
  auditHead: () => request("/audit/head", AuditHead),

  // human oversight: kill switch (rule K1)
  paymentsSwitch: (enabled: boolean, reason = "") =>
    request("/admin/payments", PaymentsSwitch, {
      method: "POST",
      json: { enabled, reason },
    }),

  // demo buttons
  demoReset: () => request("/demo/reset", DemoResetResult, { method: "POST" }),
  demoDeliver: (orderId: string, damaged = false) =>
    request(`/demo/orders/${id(orderId)}/deliver`, OrderView, {
      method: "POST",
      json: { damaged },
    }),
  fastForward: (orderId: string, timer: DemoTimer) =>
    request(`/demo/orders/${id(orderId)}/fast-forward`, OrderView, {
      method: "POST",
      json: { timer },
    }),
};
