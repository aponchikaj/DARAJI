// Mandate form: the user's limits for the agent (MandateTerms in contracts.py).
import { z } from "zod";

import { CATEGORY_ID, type MandateTermsInput } from "@/api/schemas";
import type { Dict } from "@/i18n/ka";

/** Highest mandate limit the form accepts (GEL). */
export const MAX_MANDATE_AMOUNT = 20_000;

const isoDay = (d: Date) => d.toISOString().slice(0, 10);

/** `m`: validation messages in the current UI language. `allowed`: category ids from GET /api/categories
 *  (omit it to accept any well-formed id; the backend's Policy P2 still checks every purchase). */
export function makeMandateFormSchema(
  today: Date,
  m: Dict["validation"],
  allowed?: readonly string[],
) {
  return z
    .object({
      max_amount: z
        .number({ error: m.amountRequired })
        .positive(m.amountPositive)
        .max(MAX_MANDATE_AMOUNT, m.amountMax),
      categories: z
        .array(
          z
            .string()
            .regex(CATEGORY_ID)
            .refine((c) => !allowed || allowed.includes(c)),
        )
        .min(1, m.categoryRequired),
      deadline: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, m.dateRequired),
      auto_approve_limit: z.number({ error: m.amountRequired }).min(0),
      auto_refund_limit: z.number({ error: m.amountRequired }).min(0),
      require_cashback: z.boolean(),
      description_ka: z.string().max(200, m.descriptionMax),
    })
    .refine((f) => f.auto_approve_limit <= f.max_amount, {
      path: ["auto_approve_limit"],
      message: m.autoApproveOverBudget,
    })
    .refine((f) => f.deadline >= isoDay(today), {
      path: ["deadline"],
      message: m.deadlinePast,
    });
}

export type MandateForm = z.infer<ReturnType<typeof makeMandateFormSchema>>;

export function defaultMandateForm(today: Date): MandateForm {
  return {
    max_amount: 300,
    categories: ["headphones"],
    deadline: isoDay(new Date(today.getTime() + 7 * 86_400_000)),
    auto_approve_limit: 150,
    auto_refund_limit: 300,
    require_cashback: false,
    description_ka: "უსადენო ყურსასმენი ფასდაკლებით",
  };
}

export const toTerms = (f: MandateForm): MandateTermsInput => ({
  ...f,
  currency: "GEL",
});
