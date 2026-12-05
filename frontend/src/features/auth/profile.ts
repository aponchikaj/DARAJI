// Profile lives in Supabase user_metadata. The role is a UI gate only: the backend admin token is the real guard.
import type { User } from "@supabase/supabase-js";
import { z } from "zod";

export const Role = z.enum(["user", "operator"]);
export type Role = z.infer<typeof Role>;

export const Profile = z.object({
  full_name: z.string().catch(""),
  locale: z.enum(["ka", "en"]).catch("ka"),
  role: Role.catch("user"),
  max_amount: z.number().nonnegative().catch(1500),
  auto_approve_limit: z.number().nonnegative().catch(300),
  auto_refund_limit: z.number().nonnegative().catch(500),
});
export type Profile = z.infer<typeof Profile>;

export function profileOf(user: User | null | undefined): Profile {
  return Profile.parse(user?.user_metadata ?? {});
}

/** Two letters for the avatar: initials of the name, else of the email. */
export function initials(user: User | null | undefined): string {
  const name = profileOf(user).full_name.trim();
  const src = name || user?.email || "?";
  const parts = src.split(/[\s@._-]+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "?") + (parts[1]?.[0] ?? "")).toUpperCase();
}
