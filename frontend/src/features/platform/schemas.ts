// Form schemas for the platform pages. Limits mirror production-plan.md (dispute description <= 2000,
// ticket message <= 4000, review comment <= 1000, card = brand/last4/expiry only). Fields stay strings
// in the form; submit handlers convert them.
import { z } from "zod";

import { DISPUTE_REASONS, TICKET_CATEGORIES } from "@/api/me.schemas";
import type { Dict } from "@/i18n";

import { maxMsg } from "./format";

export const LIMITS = {
  disputeDescription: 2000,
  ticketBody: 4000,
  ticketSubject: 200,
  reviewComment: 1000,
  adminNote: 2000,
  // backend AddressIn
  addressLabel: 60,
  addressRecipient: 120,
  addressCity: 80,
  addressLine: 200,
  orderId: 64,
  productId: 64,
} as const;

/** Same patterns as backend users/models.py (PHONE_PATTERN, postal_code, PRODUCT_ID_PATTERN). */
export const PHONE = /^\+?[0-9 ()-]{5,32}$/;
export const POSTAL = /^[0-9A-Za-z -]{3,10}$/;
export const PRODUCT_ID = /^[A-Za-z0-9_-]{1,64}$/;

/** Optional field: empty, or matching the pattern. */
function optPattern(t: Dict, max: number, re: RegExp) {
  return text(t, max, false).refine(
    (s) => !s || re.test(s),
    t.platform.common.badFormat,
  );
}

function text(t: Dict, max: number, required = true) {
  const c = t.platform.common;
  const base = z.string().trim().max(max, maxMsg(c.tooLong, max));
  return required ? base.min(1, c.required) : base;
}

const MONEY = /^\d+([.,]\d{1,2})?$/;
/** "12,50" or "12.5" -> 12.5; "" -> null. */
export function parseMoney(s: string): number | null {
  const v = s.trim();
  return v ? Number(v.replace(",", ".")) : null;
}

/** A 13-19 digit run anywhere (a card number): the backend answers 422, the form never sends it. */
export const CARD_NUMBER = /\d[\d -]{11,}\d/;
export function looksLikeCardNumber(s: string): boolean {
  const m = s.match(CARD_NUMBER);
  if (!m) return false;
  const digits = m[0].replace(/\D/g, "").length;
  return digits >= 13 && digits <= 19;
}

export function disputeSchema(t: Dict) {
  return z.object({
    reason: z.enum(DISPUTE_REASONS),
    description: text(t, LIMITS.disputeDescription),
  });
}

export function reviewSchema(t: Dict) {
  return z.object({
    rating: z.enum(["1", "2", "3", "4", "5"]),
    comment: text(t, LIMITS.reviewComment, false),
  });
}

export function ticketSchema(t: Dict) {
  return z.object({
    subject: text(t, LIMITS.ticketSubject),
    category: z.enum(TICKET_CATEGORIES),
    body: text(t, LIMITS.ticketBody),
    order_id: text(t, LIMITS.orderId, false),
  });
}

export function messageSchema(t: Dict) {
  return z.object({ body: text(t, LIMITS.ticketBody) });
}

export function contactSchema(t: Dict, needsEmail: boolean) {
  const c = t.platform.common;
  return z.object({
    email: needsEmail
      ? z.string().trim().min(1, c.required).email(c.badEmail)
      : z.string(),
    subject: text(t, LIMITS.ticketSubject),
    body: text(t, LIMITS.ticketBody),
  });
}

export function addressSchema(t: Dict) {
  return z.object({
    label: text(t, LIMITS.addressLabel, false),
    recipient: text(t, LIMITS.addressRecipient),
    phone: optPattern(t, 32, PHONE),
    city: text(t, LIMITS.addressCity),
    line1: text(t, LIMITS.addressLine),
    line2: text(t, LIMITS.addressLine, false),
    postal_code: optPattern(t, 10, POSTAL),
  });
}

/** Card metadata only. `now` is passed in so the expiry check is testable. */
export function cardSchema(t: Dict, now: Date = new Date()) {
  const c = t.platform.cards;
  const year = now.getFullYear();
  return z
    .object({
      brand: z.string().trim().min(1, t.platform.common.required).max(20),
      last4: z.string().regex(/^\d{4}$/, c.badLast4),
      exp_month: z
        .string()
        .regex(/^\d{1,2}$/, c.badMonth)
        .refine((m) => Number(m) >= 1 && Number(m) <= 12, c.badMonth),
      exp_year: z
        .string()
        .regex(/^\d{4}$/, c.badYear)
        .refine((y) => Number(y) >= year && Number(y) <= year + 20, c.badYear),
    })
    .refine(
      (v) =>
        Number(v.exp_year) > year ||
        (Number(v.exp_year) === year &&
          Number(v.exp_month) >= now.getMonth() + 1),
      { message: c.expired, path: ["exp_month"] },
    );
}

export function watchSchema(t: Dict) {
  const c = t.platform.common;
  return z.object({
    merchant_id: z.string().min(1, c.required),
    product_id: text(t, LIMITS.productId).refine(
      (s) => PRODUCT_ID.test(s),
      c.badFormat,
    ),
    target_price: z
      .string()
      .trim()
      .refine((s) => !s || MONEY.test(s), c.badNumber),
  });
}

export function targetSchema(t: Dict) {
  return z.object({
    target_price: z
      .string()
      .trim()
      .refine((s) => !s || MONEY.test(s), t.platform.common.badNumber),
  });
}
