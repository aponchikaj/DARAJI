// Mandate form: the user's limits for the agent (MandateTerms in contracts.py).
import { z } from "zod";

import type { MandateTermsInput } from "@/api/schemas";

/** Categories the merchant catalogs carry. */
export const CATEGORIES = ["headphones", "accessories"] as const;

const isoDay = (d: Date) => d.toISOString().slice(0, 10);

export function makeMandateFormSchema(today: Date) {
  return z
    .object({
      max_amount: z
        .number({ error: "მიუთითე თანხა" })
        .positive("თანხა დადებითი უნდა იყოს")
        .max(5000, "მაქსიმუმი 5000 ₾"),
      categories: z
        .array(z.enum(CATEGORIES))
        .min(1, "აირჩიე ერთი კატეგორია მაინც"),
      deadline: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "მიუთითე თარიღი"),
      auto_approve_limit: z.number({ error: "მიუთითე თანხა" }).min(0),
      auto_refund_limit: z.number({ error: "მიუთითე თანხა" }).min(0),
      require_cashback: z.boolean(),
      description_ka: z.string().max(200, "მაქსიმუმ 200 სიმბოლო"),
    })
    .refine((f) => f.auto_approve_limit <= f.max_amount, {
      path: ["auto_approve_limit"],
      message: "ავტომატური დადასტურების ლიმიტი ბიუჯეტს ვერ გადააჭარბებს",
    })
    .refine((f) => f.deadline >= isoDay(today), {
      path: ["deadline"],
      message: "ვადა წარსულშია",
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
