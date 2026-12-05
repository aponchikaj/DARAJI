// AI-24: live agent steps over Server-Sent Events, written into the same cache entry the polling hook
// (useChatSteps) reads. The browser resends Last-Event-ID on its own reconnects. If the stream fails
// before it ever opened (or is closed for good), this chat falls back to polling for the rest of the
// browser session.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { API_BASE } from "./client";
import { qk } from "./hooks";
import { AgentStep, ChatFinalFrame, type StepsPage } from "./schemas";

/** Merge one `step` frame (running -> done/error, or a new step) into the polled steps page. */
export function applyStepFrame(
  prev: StepsPage | undefined,
  step: AgentStep,
): StepsPage {
  if (!prev)
    return { steps: [step], next: step.i + 1, busy: true, turn: step.turn };
  const known = prev.steps.some((s) => s.i === step.i);
  const steps = known
    ? prev.steps.map((s) => (s.i === step.i ? step : s))
    : [...prev.steps, step].sort((a, b) => a.i - b.i);
  return {
    steps,
    next: Math.max(prev.next, step.i + 1),
    busy: true,
    turn: Math.max(prev.turn, step.turn),
  };
}

/** The `final` frame ends the turn. */
export function applyFinalFrame(
  prev: StepsPage | undefined,
  final: ChatFinalFrame,
): StepsPage {
  return {
    steps: prev?.steps ?? [],
    next: prev?.next ?? 0,
    busy: false,
    turn: Math.max(prev?.turn ?? 0, final.turn),
  };
}

/** Chats whose stream failed once: they poll from now on. */
const failed = new Set<string>();

export const sseSupported = () => typeof EventSource !== "undefined";

function parse(data: string): unknown {
  try {
    return JSON.parse(data);
  } catch {
    return null;
  }
}

/**
 * Open the event stream while `active`. Returns `poll: true` when the caller must poll instead
 * (no EventSource, the stream failed once in this session, or the browser is reconnecting).
 */
export function useChatEvents(sessionId: string, active: boolean) {
  const qc = useQueryClient();
  const [broken, setBroken] = useState(
    () => !sseSupported() || failed.has(sessionId),
  );
  const [reconnecting, setReconnecting] = useState(false);
  const off = broken || failed.has(sessionId) || !sseSupported();

  useEffect(() => {
    if (!active || off) return;
    const es = new EventSource(
      `${API_BASE}/chat/${encodeURIComponent(sessionId)}/events`,
    );
    let opened = false;
    const key = qk.steps(sessionId);

    es.onopen = () => {
      opened = true;
      setReconnecting(false);
    };
    es.addEventListener("step", (ev) => {
      const step = AgentStep.safeParse(parse((ev as MessageEvent).data));
      if (step.success)
        qc.setQueryData<StepsPage>(key, (p) => applyStepFrame(p, step.data));
    });
    es.addEventListener("final", (ev) => {
      const fin = ChatFinalFrame.safeParse(parse((ev as MessageEvent).data));
      if (fin.success)
        qc.setQueryData<StepsPage>(key, (p) => applyFinalFrame(p, fin.data));
    });
    es.onerror = () => {
      if (!opened || es.readyState === EventSource.CLOSED) {
        failed.add(sessionId);
        es.close();
        setBroken(true);
        setReconnecting(false);
      } else {
        setReconnecting(true); // the browser retries with Last-Event-ID; poll meanwhile
      }
    };
    return () => {
      es.close();
      setReconnecting(false);
    };
  }, [active, off, sessionId, qc]);

  return { poll: off || reconnecting };
}
