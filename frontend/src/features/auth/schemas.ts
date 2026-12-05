import { z } from "zod";

import type { Dict } from "@/i18n";

export function signInSchema(t: Dict) {
  return z.object({
    email: z.string().trim().min(1, t.auth.required).email(t.auth.badEmail),
    password: z.string().min(1, t.auth.required),
  });
}
export function signUpSchema(t: Dict) {
  return z.object({
    full_name: z.string().trim().min(1, t.auth.required).max(80),
    email: z.string().trim().min(1, t.auth.required).email(t.auth.badEmail),
    password: z.string().min(8, t.auth.shortPassword),
  });
}
export function emailSchema(t: Dict) {
  return z.object({ email: z.string().trim().min(1, t.auth.required).email(t.auth.badEmail) });
}
export function passwordSchema(t: Dict) {
  return z.object({ password: z.string().min(8, t.auth.shortPassword) });
}
