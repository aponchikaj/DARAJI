// Zod schemas for every /api response. Mirrors backend/src/daraji_backend/contracts.py and the
// dict shapes built in orchestrator/app.py, service.py, agent/shopper.py, audit/log.py, ap2/bundle.py.
// contracts.test.ts re-reads contracts.py so enum drift fails the tests.
// Timestamps stay plain strings: a strict date format check is not worth a broken demo.
import { z } from "zod";

// Strings written by the LLM or by a merchant are clipped at the boundary (AI-45): React already
// renders them as plain text, the cap keeps an injected or runaway text from flooding the UI.
export const MAX_TEXT = { short: 200, reason: 600, reply: 4000 } as const;
const clip = (n: number) => (s: string) =>
  s.length > n ? `${s.slice(0, n - 1)}…` : s;
const capped = (n: number) => z.string().transform(clip(n));

// --- contracts.py ------------------------------------------------------------

export const ORDER_STATES = [
  "MANDATE_SET",
  "CHECKOUT_READY",
  "APPROVAL_PENDING",
  "PAYMENT_CREATED",
  "HELD",
  "INSPECTING",
  "CAPTURED",
  "PARTIAL_CAPTURED",
  "RELEASED",
  "HUMAN_REVIEW",
  "PAYMENT_FAILED",
  "DENIED",
] as const;
export const OrderState = z.enum(ORDER_STATES);
export type OrderState = z.infer<typeof OrderState>;

export const TERMINAL_STATES: ReadonlySet<OrderState> = new Set([
  "CAPTURED",
  "PARTIAL_CAPTURED",
  "RELEASED",
]);

export const MandateTerms = z.object({
  max_amount: z.number().positive(),
  currency: z.string(),
  categories: z.array(z.string()),
  deadline: z.string(), // YYYY-MM-DD
  auto_approve_limit: z.number(),
  auto_refund_limit: z.number(),
  require_cashback: z.boolean(),
  description_ka: z.string(),
});
export type MandateTerms = z.infer<typeof MandateTerms>;
/** Request body: the backend fills defaults for everything except max_amount and deadline. */
export type MandateTermsInput = Pick<MandateTerms, "max_amount" | "deadline"> &
  Partial<MandateTerms>;

export const OpenMandate = z.object({
  mandate_id: z.string(),
  terms: MandateTerms,
  jwt: z.string().nullable(),
  status: z.enum(["draft", "active", "closed"]),
  created_at: z.string(),
});
export type OpenMandate = z.infer<typeof OpenMandate>;

export const CheckoutItem = z.object({
  product_id: z.string(),
  name: capped(MAX_TEXT.short),
  category: z.string(),
  qty: z.number().int(),
  unit_price: z.number(),
  old_price: z.number().nullable(),
});
export type CheckoutItem = z.infer<typeof CheckoutItem>;

export const CheckoutClaims = z.object({
  checkout_id: z.string(),
  merchant_id: z.string(),
  items: z.array(CheckoutItem),
  total: z.number(),
  currency: z.string(),
  delivery_by: z.string(),
  reservation_id: z.string(),
  promo_id: z.string().nullable(),
});
export type CheckoutClaims = z.infer<typeof CheckoutClaims>;

export const Outcome = z.enum(["ALLOW", "NEEDS_APPROVAL", "DENY"]);
export type Outcome = z.infer<typeof Outcome>;

export const RULE_CODES = [
  "P1",
  "P2",
  "P3",
  "P4",
  "P5",
  "P6",
  "P7",
  "P8",
  "P9",
  "P10",
  "P12", // intent match: the item is what the user asked for, not a pricier one
  "V1", // spend velocity cap (per hour / per day, across mandates)
  "K1", // kill switch: payments stopped by a person
] as const;

export const RuleResult = z.object({
  code: z.string(),
  ok: z.boolean(),
  on_fail: Outcome,
  reason_ka: capped(MAX_TEXT.reason),
});
export type RuleResult = z.infer<typeof RuleResult>;

export const Decision = z.object({
  outcome: Outcome,
  failed_rules: z.array(z.string()),
  reasons_ka: z.array(capped(MAX_TEXT.reason)),
  rules: z.array(RuleResult),
});
export type Decision = z.infer<typeof Decision>;

export const Verdict = z.object({
  product_match: z.enum(["match", "mismatch", "cannot_tell"]),
  damage: z.enum(["none", "minor", "major", "cannot_tell"]),
  evidence_quality: z.enum(["clear", "unclear"]),
  confidence: z.number().min(0).max(1),
  findings_ka: z.array(capped(MAX_TEXT.reason)),
  missing_evidence_ka: z.array(capped(MAX_TEXT.reason)),
});
export type Verdict = z.infer<typeof Verdict>;

export const SettlementAction = z.object({
  kind: z.enum([
    "capture_full",
    "capture_partial",
    "release",
    "human_review",
    "offer_discount",
    "ask_more_evidence",
  ]),
  amount: z.number().nullable(),
  reasons_ka: z.array(capped(MAX_TEXT.reason)),
});
export type SettlementAction = z.infer<typeof SettlementAction>;

export const HistoryEntry = z.object({
  from: OrderState,
  to: OrderState,
  at: z.string(),
  reason: z.string(),
});
export type HistoryEntry = z.infer<typeof HistoryEntry>;

/** Order as app.py order_view() sends it: JWTs and receipts removed, receipts_count added. */
export const OrderView = z.object({
  order_id: z.string(),
  mandate_id: z.string(),
  state: OrderState,
  merchant_id: z.string(),
  checkout_id: z.string(),
  checkout: CheckoutClaims,
  total: z.number(),
  decision: Decision.nullable(),
  pay_id: z.string().nullable(),
  approval_url: z.string().nullable(),
  tbc_status: z.string().nullable(),
  result_code: z.string().nullable(),
  confirmed_amount: z.number().nullable(),
  receipts_count: z.number().int(),
  merchant_order_id: z.string().nullable(),
  payment_created_at: z.string().nullable(),
  held_at: z.string().nullable(),
  delivered_at: z.string().nullable(),
  inspection_attempts: z.number().int(),
  complaint_count: z.number().int(),
  verdict: Verdict.nullable(),
  pending_offer: z.number().nullable(),
  fraud_signals: z.array(z.string()),
  warning: z.string().nullable(),
  history: z.array(HistoryEntry),
  created_at: z.string(),
  updated_at: z.string(),
});
export type OrderView = z.infer<typeof OrderView>;

// --- health ------------------------------------------------------------------

/** Live state of the shopping agent's model chain (agent/llm.py llm_status). null in mock mode. */
export const LlmStatus = z.object({
  primary: z.string().nullable(),
  backup: z.string().nullable(),
  breaker_open: z.boolean(),
  last_provider: z.string().nullable(),
  fallbacks: z.number().int(),
});
export type LlmStatus = z.infer<typeof LlmStatus>;

export const Health = z.object({
  status: z.string(),
  ok: z.boolean(),
  payment_mode: z.string(),
  tbc_base_url: z.string(),
  llm: z.string(),
  llm_fallback: z.string().optional(), // "groq" when the backup model is configured
  payments_enabled: z.boolean().optional(), // false = kill switch on (rule K1)
  admin_open: z.boolean().optional(), // false = admin/demo routes need X-Admin-Token (AI-65)
  llm_status: LlmStatus.nullable().optional(), // null = mock mode; missing = older backend
  audit_chain_ok: z.boolean(),
  audit_broken_at: z.number().nullable(),
});
export type Health = z.infer<typeof Health>;

// --- categories (GET /api/categories, merchants/categories.py) ----------------

/** Category ids are plain snake_case words; labels are the backend's fixed map, never merchant text. */
export const CATEGORY_ID = /^[a-z][a-z_]{0,31}$/;
export const Category = z.object({
  id: z.string().regex(CATEGORY_ID),
  label_ka: capped(MAX_TEXT.short),
  label_en: capped(MAX_TEXT.short),
});
export type Category = z.infer<typeof Category>;
export const CategoryList = z.array(Category).max(100);
export type CategoryList = z.infer<typeof CategoryList>;

// --- products/compare (service.compare_products) ------------------------------

export const CompareItem = z.object({
  merchant_id: z.string(),
  merchant_name: z.string(),
  product_id: z.string(),
  name: capped(MAX_TEXT.short),
  category: z.string().nullish(),
  price: z.number(),
  old_price: z.number().nullish(),
  claimed_discount_pct: z.number(),
  real_discount_pct: z.number().nullable(),
  median_30d: z.number().nullable(),
  discount_honest: z.boolean().nullable(), // null = no discount claimed
  in_stock_claimed: z.boolean().nullish(), // the merchant's claim; truth shows on reserve
  delivery_days: z.number().nullish(),
  promo_id: z.string().nullish(),
});
export type CompareItem = z.infer<typeof CompareItem>;

export const Comparison = z.object({
  query: z.string(),
  max_price: z.number().nullable(),
  items: z.array(CompareItem),
  blocked_merchants: z.array(z.string()),
  errors: z.record(z.string(), z.unknown()),
});
export type Comparison = z.infer<typeof Comparison>;

/** GET /api/products/{merchant}/{product} (AI-72): typed fields; description only after the injection filter. */
export const ProductDetail = z.looseObject({
  merchant_id: z.string(),
  id: z.string().nullish(),
  name: capped(MAX_TEXT.short).nullish(),
  category: z.string().nullish(),
  price: z.number().nullish(),
  old_price: z.number().nullish(),
  in_stock: z.boolean().nullish(),
  delivery_days: z.number().nullish(),
  promo_id: z.string().nullish(),
  color: z.string().nullish(),
  model: z.string().nullish(),
  description: capped(MAX_TEXT.reply).nullish(),
  description_quarantined: z.boolean().nullish(),
  quarantined: z.boolean().nullish(), // a typed field tried to instruct the agent: stub only
});
export type ProductDetail = z.infer<typeof ProductDetail>;

/** GET /api/products/{merchant}/promo/{promo} (AI-72): typed promo terms; text only after the filter. */
export const PromoDetail = z.looseObject({
  merchant_id: z.string(),
  promo_id: z.string().nullish(),
  cashback_percent: z.number().nullish(),
  min_amount: z.number().nullish(),
  eligible_cards: z.array(z.string()).nullish(),
  excluded_categories: z.array(z.string()).nullish(),
  valid_until: z.string().nullish(),
  text: capped(MAX_TEXT.reply).nullish(),
  text_quarantined: z.boolean().nullish(),
});
export type PromoDetail = z.infer<typeof PromoDetail>;

// --- chat (agent/shopper.py) ---------------------------------------------------

export const AgentStep = z.object({
  i: z.number().int(),
  turn: z.number().int(),
  tool: z.string(),
  status: z.enum(["running", "done", "error"]),
  label_ka: capped(MAX_TEXT.reason),
  result_ka: capped(MAX_TEXT.reason).nullable(),
  started_at: z.string(),
});
export type AgentStep = z.infer<typeof AgentStep>;

const MandateDraftEvent = z.object({
  type: z.literal("mandate_draft"),
  mandate_id: z.string(),
  terms: MandateTerms,
});
const ComparisonEvent = Comparison.extend({ type: z.literal("comparison") });
const OutOfStockEvent = z.object({
  type: z.literal("out_of_stock"),
  merchant_id: z.string(),
  product_id: z.string(),
});
const DecisionEvent = z.object({
  type: z.literal("decision"),
  order_id: z.string(),
  outcome: Outcome,
  failed_rules: z.array(z.string()),
  reasons_ka: z.array(capped(MAX_TEXT.reason)),
  // the chat history (GET /api/chat/{id}) drops approval_url; required here, such an event slipped into
  // OtherEvent and its reasons_ka lost the text cap
  approval_url: z.string().nullish(),
  state: OrderState,
});
const LoopLimitEvent = z.object({ type: z.literal("loop_limit") });

/** One offer from research_product (backend orchestrator/research.py Offer). */
export const ResearchOffer = z.looseObject({
  merchant_id: z.string(),
  merchant_name: capped(MAX_TEXT.short),
  product_id: z.string(),
  name: capped(MAX_TEXT.short),
  price: z.number(),
  effective_price: z.number(),
  cashback_amount: z.number(),
  local: z.boolean(),
  city: z.string().nullish(),
  match: z.enum(["chosen", "same", "similar"]),
  discount_honest: z.boolean().nullable(),
  real_discount_pct: z.number().nullable(),
  delivery_by: z.string(),
  eligible: z.boolean(),
  trust_notes_ka: z.array(capped(MAX_TEXT.reason)),
});
export type ResearchOffer = z.infer<typeof ResearchOffer>;
export const ProductResearchEvent = z.looseObject({
  type: z.literal("product_research"),
  verdict: z.enum(["keep", "switch_recommended"]),
  chosen: ResearchOffer,
  best: ResearchOffer.nullable(),
  reasons_ka: z.array(capped(MAX_TEXT.reason)),
});
export type ProductResearchEvent = z.infer<typeof ProductResearchEvent>;
/** GET /api/products/research: the same research the agent runs, for one product. */
export const ProductResearch = z.object({
  ok: z.boolean(),
  chosen: ResearchOffer,
  alternatives: z.array(ResearchOffer).default([]),
  ineligible: z.array(ResearchOffer).default([]),
  best: ResearchOffer.nullable(),
  verdict: z.enum(["keep", "switch_recommended"]),
  reasons_ka: z.array(capped(MAX_TEXT.reason)),
});
export type ProductResearch = z.infer<typeof ProductResearch>;
/** answer_question found KB chunks (AI-35). The backend sends ids; titles/verified are optional extras. */
export const KbSource = z.object({
  id: z.string(),
  title: capped(MAX_TEXT.short).nullish(),
  verified: z.boolean().nullish(),
});
export type KbSource = z.infer<typeof KbSource>;
export const KbSourcesEvent = z.looseObject({
  type: z.literal("kb_sources"),
  ids: z.array(z.string()).default([]),
  chunks: z.array(KbSource).optional(),
});
export type KbSourcesEvent = z.infer<typeof KbSourcesEvent>;
/** remember_preference stored one allowlisted value (AI-25). */
export const PreferenceSavedEvent = z.looseObject({
  type: z.literal("preference_saved"),
  key: z.string(),
  value: z.unknown(),
});
export type PreferenceSavedEvent = z.infer<typeof PreferenceSavedEvent>;
/** plan-commit (AGENT_PLAN_COMMIT on): the agent fixed its candidate list. */
export const PlanEvent = z.looseObject({
  type: z.literal("plan"),
  candidates: z.array(z.string()).default([]),
});
export type PlanEvent = z.infer<typeof PlanEvent>;
// Unknown event types pass through instead of failing the whole reply.
const OtherEvent = z.looseObject({ type: z.string() });

export const ChatEvent = z.union([
  MandateDraftEvent,
  ComparisonEvent,
  OutOfStockEvent,
  DecisionEvent,
  LoopLimitEvent,
  ProductResearchEvent,
  KbSourcesEvent,
  PreferenceSavedEvent,
  PlanEvent,
  OtherEvent,
]);
export type ChatEvent = z.infer<typeof ChatEvent>;
export type DecisionEvent = z.infer<typeof DecisionEvent>;
export type MandateDraftEvent = z.infer<typeof MandateDraftEvent>;

/** Why an LLM call failed (agent/llm.py LLMError.kind). Only "unavailable" is worth a retry. */
export const ErrorKind = z.enum([
  "unavailable",
  "refused",
  "truncated",
  "invalid",
  "auth",
]);
export type ErrorKind = z.infer<typeof ErrorKind>;

/** POST /api/chat. error/busy replies carry no mandate_id or steps. */
export const ChatReply = z.object({
  reply: capped(MAX_TEXT.reply),
  events: z.array(ChatEvent),
  mandate_id: z.string().nullish(),
  steps: z.array(AgentStep).optional(),
  error: z.boolean().optional(),
  busy: z.boolean().optional(),
  error_kind: ErrorKind.nullish(), // error replies only; the busy reply has none
  retryable: z.boolean().nullish(), // true = sending the same message again may work
  // which LLM answered: "gemini" (primary) or "groq" (backup after a Gemini failure)
  provider: z.string().nullish(),
  model: z.string().nullish(),
});
export type ChatReply = z.infer<typeof ChatReply>;

/** GET /api/chat/{session}/steps?since=n */
export const StepsPage = z.object({
  steps: z.array(AgentStep),
  next: z.number().int(),
  busy: z.boolean(),
  turn: z.number().int(),
});
export type StepsPage = z.infer<typeof StepsPage>;

/** GET /api/chat/{session}: the server's UI history (AI-68). No tool internals, no merchant text. */
export const ChatHistoryTurn = z.object({
  turn: z.number().int().nullish(),
  role: z.enum(["user", "agent"]),
  text: capped(MAX_TEXT.reply),
  events: z.array(ChatEvent).default([]),
  error: z.boolean().optional(),
});
export type ChatHistoryTurn = z.infer<typeof ChatHistoryTurn>;

export const ChatHistory = z.object({
  session_id: z.string(),
  busy: z.boolean().default(false),
  turns: z.array(ChatHistoryTurn),
});
export type ChatHistory = z.infer<typeof ChatHistory>;

/** POST /api/chat/{session}/reset */
export const ChatResetResult = z.object({ reset: z.boolean() });

/** SSE GET /api/chat/{session}/events `final` frame (agent/events.py). `step` frames are AgentStep. */
export const ChatFinalFrame = z.looseObject({
  turn: z.number().int(),
  reply: z.string(),
  error: z.boolean(),
});
export type ChatFinalFrame = z.infer<typeof ChatFinalFrame>;

/** GET /api/preferences/{session}: allowlisted values the user stated (agent/memory.py KEYS). */
export const Preferences = z.object({
  session_id: z.string(),
  preferences: z.record(z.string(), z.unknown()),
});
export type Preferences = z.infer<typeof Preferences>;

/** DELETE /api/preferences/{session}/{key} */
export const PreferenceDeleted = z.object({
  session_id: z.string(),
  key: z.string(),
  deleted: z.boolean(),
});

// --- photos, bundle, audit, demo ------------------------------------------------

/** GET /api/orders/{id}/inspection: the latest inspector verdict with its sampling meta. */
export const InspectionDetail = z.object({
  order_id: z.string(),
  verdict: Verdict.nullable(),
  samples: z.number().int().nullable(), // null = mock inspector (no sampling)
  agreement: z.string().nullable(), // "fine 3/3", "defect 2/3", "disagree", "single"
  degraded: z.boolean(), // the backup vision model answered
  provider: z.string().nullable(),
  model: z.string().nullable(),
  prompt_sha: z.string().nullable(),
  at: z.string().nullable(),
});
export type InspectionDetail = z.infer<typeof InspectionDetail>;

export const PhotosResult = z.object({
  order: OrderView,
  verdict: Verdict.nullable(),
  action: SettlementAction,
});
export type PhotosResult = z.infer<typeof PhotosResult>;

export const AuditEntry = z.object({
  seq: z.number().int(),
  ts: z.string(),
  order_id: z.string().nullable(),
  actor: z.string(),
  action: z.string(),
  detail: z.unknown(),
  prev_hash: z.string(),
  hash: z.string(),
});
export type AuditEntry = z.infer<typeof AuditEntry>;

export const AuditPage = z.object({
  chain_ok: z.boolean(),
  broken_at: z.number().nullable(),
  entries: z.array(AuditEntry),
});
export type AuditPage = z.infer<typeof AuditPage>;

/** GET /api/audit/head (audit/log.py head_snapshot): chain head plus the newest signed checkpoint. */
export const AuditCheckpoint = z.object({
  seq: z.number().int(),
  head_hash: z.string(),
  signed_at: z.string(),
  signature: z.string(),
});
export const AuditHead = z.object({
  seq: z.number().int(),
  hash: z.string(),
  checkpoint: AuditCheckpoint.nullable(),
  anchors_ok: z.boolean(),
  problem: z.string().nullable(),
});
export type AuditHead = z.infer<typeof AuditHead>;

// --- LLM usage (AI-70); cost_usd is an estimate from agent/usage.PRICES ----------------

export const LlmUsageRow = z.object({
  provider: z.string(),
  model: z.string(),
  purpose: z.string().nullable(),
  calls: z.number().int(),
  ok_calls: z.number().int(),
  tokens_in: z.number().int(),
  tokens_out: z.number().int(),
  cost_usd: z.number(),
  fallback_calls: z.number().int(),
  p95_latency_ms: z.number(),
});
export type LlmUsageRow = z.infer<typeof LlmUsageRow>;

/** GET /api/llm/usage?hours= */
export const LlmUsage = z.object({
  since: z.string(),
  hours: z.number(),
  by: z.array(LlmUsageRow),
  totals: z.object({
    calls: z.number().int(),
    ok_calls: z.number().int(),
    tokens_in: z.number().int(),
    tokens_out: z.number().int(),
    fallback_calls: z.number().int(),
    cost_usd: z.number(),
  }),
});
export type LlmUsage = z.infer<typeof LlmUsage>;

/** GET /api/chat/{session}/cost */
export const ChatCost = z.object({
  session_id: z.string(),
  calls: z.number().int(),
  tokens_in: z.number().int(),
  tokens_out: z.number().int(),
  cost_usd: z.number(),
});
export type ChatCost = z.infer<typeof ChatCost>;

export const EvidenceBundle = z.object({
  bundle: z.object({
    order_id: z.string(),
    state: OrderState,
    pay_id: z.string().nullable(),
    open_mandate: z.string().nullable(),
    checkout_jwt: z.string(),
    checkout_mandate: z.string().nullable(),
    payment_mandate: z.string().nullable(),
    receipts: z.array(z.string()),
    photos_sha256: z.array(z.string()),
    inspector_verdict: Verdict.nullable(),
    fraud_signals: z.array(z.string()),
    audit: z.array(AuditEntry),
    amounts: z.object({
      authorized: z.number(),
      pending_offer: z.number().nullable(),
      confirmed: z.number().nullable(),
      returned: z.number().nullable(),
    }),
  }),
  verification: z.object({ ok: z.boolean(), problems: z.array(z.string()) }),
});
export type EvidenceBundle = z.infer<typeof EvidenceBundle>;

// GET /api/orders/{id}/verify (ap2/bundle.py verify_chain): one independent check per AP2 link.
export const EvidenceCheck = z.object({
  id: z.string(),
  label_ka: z.string(),
  ok: z.boolean(),
  detail_ka: z.string(),
});
export type EvidenceCheck = z.infer<typeof EvidenceCheck>;

export const EvidenceVerification = z.object({
  ok: z.boolean(),
  checks: z.array(EvidenceCheck),
});
export type EvidenceVerification = z.infer<typeof EvidenceVerification>;

export const PaymentsSwitch = z.object({ payments_enabled: z.boolean() });
export type PaymentsSwitch = z.infer<typeof PaymentsSwitch>;

export const DemoResetResult = z.object({
  ok: z.boolean(),
  schema: z.string(),
  previous_schema: z.string(),
  previous_last_hash: z.string().nullable(),
  released_holds: z.array(z.string()),
  not_released: z.array(z.string()),
  merchants: z.record(z.string(), z.unknown()),
});
export type DemoResetResult = z.infer<typeof DemoResetResult>;

// --- request bodies (app.py) ------------------------------------------------------

export type HumanAction = "capture_full" | "capture_partial" | "release";
export type DemoTimer = "auto_capture" | "hold_expiry";
