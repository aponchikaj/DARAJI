// Realistic sample responses (shapes copied from the backend code) for building screens before the
// backend runs and for tests. Types are the schema *inputs*, so a drifted fixture fails the build.
import type { z } from "zod";

import type {
  AuditPage,
  ChatReply,
  Comparison,
  EvidenceBundle,
  Health,
  InspectionDetail,
  OpenMandate,
  OrderView,
  PhotosResult,
  ProductResearch,
  ResearchOffer,
  StepsPage,
} from "./schemas";

type In<T extends z.ZodType> = z.input<T>;

export const mandateFixture: In<typeof OpenMandate> = {
  mandate_id: "MND-1001",
  terms: {
    max_amount: 300,
    currency: "GEL",
    categories: ["headphones", "accessories"],
    deadline: "2026-12-11",
    auto_approve_limit: 150,
    auto_refund_limit: 300,
    require_cashback: false,
    description_ka: "უსადენო ყურსასმენი ფასდაკლებით",
  },
  jwt: "eyJhbGciOiJFUzI1NiJ9.e30.sig",
  status: "active",
  created_at: "2026-12-05T10:00:00+04:00",
};

export const orderFixture: In<typeof OrderView> = {
  order_id: "ORD-1001",
  mandate_id: "MND-1001",
  state: "HELD",
  merchant_id: "merchant_a",
  checkout_id: "CO-A-1",
  checkout: {
    checkout_id: "CO-A-1",
    merchant_id: "merchant_a",
    items: [
      {
        product_id: "A-101",
        name: "Sony WH-1000XM5",
        category: "headphones",
        qty: 1,
        unit_price: 189,
        old_price: 249,
      },
    ],
    total: 189,
    currency: "GEL",
    delivery_by: "2026-12-09",
    reservation_id: "RSV-1",
    promo_id: null,
  },
  total: 189,
  decision: {
    outcome: "NEEDS_APPROVAL",
    failed_rules: ["P9"],
    reasons_ka: [
      "თანხა 189.00 GEL აღემატება ავტომატური დადასტურების ლიმიტს 150.00 GEL",
    ],
    rules: [
      { code: "P1", ok: true, on_fail: "DENY", reason_ka: "" },
      { code: "P6", ok: true, on_fail: "NEEDS_APPROVAL", reason_ka: "" },
      {
        code: "P9",
        ok: false,
        on_fail: "NEEDS_APPROVAL",
        reason_ka: "ლიმიტს აღემატება",
      },
    ],
  },
  pay_id: "tpay-123",
  approval_url: "http://localhost:8200/checkout/tpay-123",
  tbc_status: "WaitingConfirm",
  result_code: null,
  confirmed_amount: null,
  receipts_count: 1,
  merchant_order_id: "MO-1",
  payment_created_at: "2026-12-05T10:01:00+00:00",
  held_at: "2026-12-05T10:02:00+00:00",
  delivered_at: null,
  inspection_attempts: 0,
  complaint_count: 0,
  verdict: null,
  pending_offer: null,
  fraud_signals: [],
  warning: null,
  history: [
    {
      from: "CHECKOUT_READY",
      to: "APPROVAL_PENDING",
      at: "2026-12-05T10:00:30+00:00",
      reason: "P9",
    },
    {
      from: "APPROVAL_PENDING",
      to: "PAYMENT_CREATED",
      at: "2026-12-05T10:01:00+00:00",
      reason: "human approved",
    },
    {
      from: "PAYMENT_CREATED",
      to: "HELD",
      at: "2026-12-05T10:02:00+00:00",
      reason: "WaitingConfirm",
    },
  ],
  created_at: "2026-12-05T10:00:30+00:00",
  updated_at: "2026-12-05T10:02:00+00:00",
};

export const comparisonFixture: In<typeof Comparison> = {
  query: "ყურსასმენი",
  max_price: 300,
  items: [
    {
      merchant_id: "merchant_b",
      merchant_name: "მაღაზია B",
      product_id: "B-201",
      name: "Sony WH-1000XM5",
      category: "headphones",
      price: 179,
      old_price: 315,
      claimed_discount_pct: 43,
      real_discount_pct: 5,
      median_30d: 188.5,
      discount_honest: false,
      in_stock_claimed: true,
      delivery_days: 2,
      promo_id: null,
    },
    {
      merchant_id: "merchant_a",
      merchant_name: "მაღაზია A",
      product_id: "A-101",
      name: "Sony WH-1000XM5",
      category: "headphones",
      price: 189,
      old_price: 249,
      claimed_discount_pct: 24,
      real_discount_pct: 22,
      median_30d: 242,
      discount_honest: true,
      in_stock_claimed: true,
      delivery_days: 3,
      promo_id: "PROMO-1",
    },
  ],
  blocked_merchants: [],
  errors: {},
};

export const chatReplyFixture: In<typeof ChatReply> = {
  reply: "მაღაზია B-ს ფასდაკლება ყალბია. ვირჩევ მაღაზია A-ს.",
  events: [
    { type: "comparison", ...comparisonFixture },
    { type: "out_of_stock", merchant_id: "merchant_b", product_id: "B-201" },
    {
      type: "decision",
      order_id: "ORD-1001",
      outcome: "NEEDS_APPROVAL",
      failed_rules: ["P9"],
      reasons_ka: ["ლიმიტს აღემატება"],
      approval_url: null,
      state: "APPROVAL_PENDING",
    },
  ],
  mandate_id: "MND-1001",
  steps: [
    {
      i: 0,
      turn: 1,
      tool: "search_products",
      status: "done",
      label_ka: "ვეძებ: ყურსასმენი",
      result_ka: "ნაპოვნია 2",
      started_at: "2026-12-05T10:00:01+00:00",
    },
  ],
};

export const stepsFixture: In<typeof StepsPage> = {
  steps: [
    {
      i: 0,
      turn: 1,
      tool: "reserve",
      status: "running",
      label_ka: "ვჯავშნი B-201",
      result_ka: null,
      started_at: "2026-12-05T10:00:02+00:00",
    },
  ],
  next: 1,
  busy: true,
  turn: 1,
};

export const auditFixture: In<typeof AuditPage> = {
  chain_ok: true,
  broken_at: null,
  entries: [
    {
      seq: 1,
      ts: "2026-12-05T14:00:00.000001+04:00",
      order_id: null,
      actor: "human",
      action: "mandate_confirmed",
      detail: { mandate_id: "MND-1001" },
      prev_hash: "0".repeat(64),
      hash: "a".repeat(64),
    },
    {
      seq: 2,
      ts: "2026-12-05T14:00:30.000001+04:00",
      order_id: "ORD-1001",
      actor: "policy",
      action: "decision",
      detail: { outcome: "NEEDS_APPROVAL", failed_rules: ["P9"] },
      prev_hash: "a".repeat(64),
      hash: "b".repeat(64),
    },
  ],
};

export const photosResultFixture: In<typeof PhotosResult> = {
  order: {
    ...orderFixture,
    state: "INSPECTING",
    pending_offer: 160.65,
    inspection_attempts: 1,
  },
  verdict: {
    product_match: "match",
    damage: "minor",
    evidence_quality: "clear",
    confidence: 0.86,
    findings_ka: ["ყუთზე პატარა ნაკაწრია"],
    missing_evidence_ka: [],
  },
  action: {
    kind: "offer_discount",
    amount: 160.65,
    reasons_ka: ["მცირე დაზიანება: 15% ფასდაკლება"],
  },
};

export const bundleFixture: In<typeof EvidenceBundle> = {
  bundle: {
    order_id: "ORD-1001",
    state: "HELD",
    pay_id: "tpay-123",
    open_mandate: "jwt.open",
    checkout_jwt: "jwt.checkout",
    checkout_mandate: "jwt.cm",
    payment_mandate: "jwt.pm",
    receipts: ["jwt.receipt"],
    photos_sha256: [],
    inspector_verdict: null,
    fraud_signals: [],
    audit: auditFixture.entries,
    amounts: {
      authorized: 189,
      pending_offer: null,
      confirmed: null,
      returned: null,
    },
  },
  verification: { ok: true, problems: [] },
};

export const healthFixture: In<typeof Health> = {
  status: "ok",
  ok: true,
  payment_mode: "emulator",
  tbc_base_url: "http://localhost:8200",
  llm: "gemini",
  llm_fallback: "groq",
  payments_enabled: true,
  llm_status: {
    primary: "gemini",
    backup: "groq",
    breaker_open: false,
    last_provider: "gemini",
    fallbacks: 0,
  },
  audit_chain_ok: true,
  audit_broken_at: null,
};

/** Both providers down: the backup's error arrives as "unavailable", worth a retry. */
export const chatReplyErrorFixture: In<typeof ChatReply> = {
  reply: "აგენტი დროებით მიუწვდომელია: მოდელი არ პასუხობს",
  events: [],
  error: true,
  error_kind: "unavailable",
  retryable: true,
};

export const inspectionFixture: In<typeof InspectionDetail> = {
  order_id: "ORD-1001",
  verdict: {
    product_match: "match",
    damage: "minor",
    evidence_quality: "clear",
    confidence: 0.86,
    findings_ka: ["ყუთის კუთხე დაჭყლეტილია"],
    missing_evidence_ka: [],
  },
  samples: 3,
  agreement: "minor 3/3",
  degraded: false,
  provider: "gemini",
  model: "gemini-2.5-flash",
  prompt_sha: "3f2a9c1b7d4e",
  at: "2026-12-05T13:20:00+04:00",
};

const offer = (
  over: Partial<In<typeof ResearchOffer>>,
): In<typeof ResearchOffer> => ({
  merchant_id: "merchant_a",
  merchant_name: "მაღაზია A",
  product_id: "A-105",
  name: "უსადენო ყურსასმენი X200",
  price: 185,
  effective_price: 175.75,
  cashback_amount: 9.25,
  local: true,
  city: "თბილისი",
  match: "same",
  discount_honest: true,
  real_discount_pct: 5,
  delivery_by: "2026-12-06",
  eligible: true,
  trust_notes_ka: [],
  ...over,
});

export const productResearchFixture: In<typeof ProductResearch> = {
  ok: true,
  chosen: offer({
    merchant_id: "merchant_b",
    merchant_name: "მაღაზია B",
    product_id: "B-104",
    price: 199,
    effective_price: 199,
    cashback_amount: 0,
    local: false,
    city: null,
    match: "chosen",
    discount_honest: false,
    real_discount_pct: 2,
    trust_notes_ka: ["ფასდაკლება გაბერილია"],
  }),
  alternatives: [offer({})],
  ineligible: [],
  best: offer({}),
  verdict: "switch_recommended",
  reasons_ka: ["იგივე მოდელი ადგილობრივ მაღაზიაში იაფია"],
};
