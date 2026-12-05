// Lenis smooth scrolling, driven by GSAP's ticker so ScrollTrigger stays in sync. Public pages only.
import Lenis from "lenis";
import { useEffect } from "react";
import { useLocation } from "react-router";

import { gsap, prefersReducedMotion, ScrollTrigger } from "./motion";

let lenis: Lenis | null = null;

/** Scroll to an element or y, smoothly when Lenis runs. */
export function scrollToTarget(target: string | HTMLElement | number, offset = -88) {
  if (lenis) lenis.scrollTo(target, { offset, duration: 1.1 });
  else if (typeof target === "number") window.scrollTo({ top: target });
  else {
    const el = typeof target === "string" ? document.querySelector(target) : target;
    el?.scrollIntoView({ block: "start" });
  }
}

export function useSmoothScroll(enabled: boolean) {
  useEffect(() => {
    if (!enabled || prefersReducedMotion()) return;
    const instance = new Lenis({ duration: 1.1, smoothWheel: true, wheelMultiplier: 0.9 });
    lenis = instance;
    instance.on("scroll", ScrollTrigger.update);
    const tick = (time: number) => instance.raf(time * 1000);
    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);
    return () => {
      gsap.ticker.remove(tick);
      instance.destroy();
      lenis = null;
    };
  }, [enabled]);
}

/** New route: start at the top (or at #hash), and let ScrollTrigger re-measure. */
export function useScrollReset() {
  const { pathname, hash } = useLocation();
  useEffect(() => {
    if (hash) {
      requestAnimationFrame(() => scrollToTarget(hash));
    } else {
      lenis?.scrollTo(0, { immediate: true });
      window.scrollTo(0, 0);
    }
    requestAnimationFrame(() => ScrollTrigger.refresh());
  }, [pathname, hash]);
}
