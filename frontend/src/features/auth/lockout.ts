// Client-side brake after repeated failed logins: 5 failures -> 60 s pause (Supabase also rate-limits).
import { useEffect, useState } from "react";

const KEY = "daraji.auth.fails";
const MAX = 5;
const PAUSE_MS = 60_000;

type Fails = { count: number; until: number };

function read(): Fails {
  try {
    return JSON.parse(sessionStorage.getItem(KEY) ?? "") as Fails;
  } catch {
    return { count: 0, until: 0 };
  }
}
function write(f: Fails) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(f));
  } catch {
    // private mode: the brake lasts for this render only
  }
}

export function recordFailure() {
  const f = read();
  const count = f.count + 1;
  write(count >= MAX ? { count: 0, until: Date.now() + PAUSE_MS } : { count, until: f.until });
}
export function clearFailures() {
  write({ count: 0, until: 0 });
}

/** Seconds left in the pause (0 when free); ticks every second. */
export function useLockout(): number {
  const [left, setLeft] = useState(() => Math.max(0, Math.ceil((read().until - Date.now()) / 1000)));
  useEffect(() => {
    const id = setInterval(() => {
      setLeft(Math.max(0, Math.ceil((read().until - Date.now()) / 1000)));
    }, 500);
    return () => clearInterval(id);
  }, []);
  return left;
}

export function mmss(sec: number): string {
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
}
