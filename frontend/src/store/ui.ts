// UI-only state (Zustand). Server data lives in TanStack Query, never here.
// Persisted in localStorage so the TBC redirect (full page load) keeps the current mandate, order and chat.
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

import type { Turn } from "@/features/chat/transcript";

function newSessionId(): string {
  return `web-${crypto.randomUUID().slice(0, 8)}`;
}

/** Keep the transcript small in localStorage. */
const MAX_TURNS = 40;

type UiState = {
  /** Shopper chat session; a new one after demo reset. */
  sessionId: string;
  currentMandateId: string | null;
  currentOrderId: string | null;
  /**
   * created_at of the object the id pointed to when we first saw it. After a demo reset the backend
   * restarts its sequences (ORD-1001 again), so the same id can name a different object: a changed
   * stamp means the id is stale.
   */
  mandateStamp: string | null;
  orderStamp: string | null;
  turns: Turn[];
  demoToolbarOpen: boolean;
  setMandate: (id: string | null) => void;
  setOrder: (id: string | null) => void;
  stampMandate: (createdAt: string) => void;
  stampOrder: (createdAt: string) => void;
  setTurns: (update: (turns: Turn[]) => Turn[]) => void;
  toggleDemoToolbar: () => void;
  resetSession: () => void;
};

export const useUi = create<UiState>()(
  persist(
    (set) => ({
      sessionId: newSessionId(),
      currentMandateId: null,
      currentOrderId: null,
      mandateStamp: null,
      orderStamp: null,
      turns: [],
      demoToolbarOpen: false,
      setMandate: (currentMandateId) =>
        set((s) =>
          s.currentMandateId === currentMandateId
            ? s
            : { currentMandateId, mandateStamp: null },
        ),
      setOrder: (currentOrderId) =>
        set((s) =>
          s.currentOrderId === currentOrderId
            ? s
            : { currentOrderId, orderStamp: null },
        ),
      stampMandate: (mandateStamp) => set({ mandateStamp }),
      stampOrder: (orderStamp) => set({ orderStamp }),
      setTurns: (update) =>
        set((s) => ({ turns: update(s.turns).slice(-MAX_TURNS) })),
      toggleDemoToolbar: () =>
        set((s) => ({ demoToolbarOpen: !s.demoToolbarOpen })),
      resetSession: () =>
        set({
          sessionId: newSessionId(),
          currentMandateId: null,
          currentOrderId: null,
          mandateStamp: null,
          orderStamp: null,
          turns: [],
        }),
    }),
    {
      name: "daraji.ui",
      storage: createJSONStorage(() => localStorage),
      partialize: (s) => ({
        sessionId: s.sessionId,
        currentMandateId: s.currentMandateId,
        currentOrderId: s.currentOrderId,
        mandateStamp: s.mandateStamp,
        orderStamp: s.orderStamp,
        turns: s.turns,
      }),
    },
  ),
);

/** Another tab changed the store (demo reset, new order): pick it up here too. */
export function syncUiAcrossTabs(): () => void {
  const onStorage = (e: StorageEvent) => {
    if (e.key === "daraji.ui") void useUi.persist.rehydrate();
  };
  window.addEventListener("storage", onStorage);
  return () => window.removeEventListener("storage", onStorage);
}
