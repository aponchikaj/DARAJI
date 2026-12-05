// Mandate form: the user's limits for the agent (MandateTerms in contracts.py).
import { z } from "zod";

import type { MandateTermsInput } from "@/api/schemas";
import type { Dict } from "@/i18n/ka";

/** Categories the merchant catalogs carry. */
export const CATEGORIES = ["headphones", "accessories"] as const;

const isoDay = (d: Date) => d.toISOString().slice(0, 10);

/** `m`: validation messages in the current UI language. */
export function makeMandateFormSchema(today: Date, m: Dict["validation"]) {
  return z
    .object({
      max_amount: z
        .number({ error: m.amountRequired })
        .positive(m.amountPositive)
        .max(5000, m.amountMax),
      categories: z.array(z.enum(CATEGORIES)).min(1, m.categoryRequired),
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
