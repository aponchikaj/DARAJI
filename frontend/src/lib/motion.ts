// Shared motion setup: GSAP + ScrollTrigger through useGSAP only, Lenis smooth scroll on public pages.
// Every animation runs inside gsap.matchMedia(FULL) so prefers-reduced-motion gets no movement.
import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

gsap.registerPlugin(useGSAP, ScrollTrigger);

/** Durations (s) and easing by intent: enter = out, move = inOut. */
export const MOTION = {
  micro: 0.12,
  fast: 0.2,
  base: 0.32,
  slow: 0.6,
  reveal: 0.8,
  stagger: 0.06,
  ease: "power3.out",
  move: "power2.inOut",
} as const;

export const FULL = "(prefers-reduced-motion: no-preference)";
export const REDUCED = "(prefers-reduced-motion: reduce)";

export function prefersReducedMotion(): boolean {
  return typeof matchMedia !== "undefined" && matchMedia(REDUCED).matches;
}

export { gsap, ScrollTrigger, useGSAP };
