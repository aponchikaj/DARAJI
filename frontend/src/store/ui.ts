// UI-only state (Zustand). Server data lives in TanStack Query, never here.
import { create } from "zustand";

function newSessionId(): string {
  return `web-${crypto.randomUUID().slice(0, 8)}`;
}

type UiState = {
  /** Shopper chat session; a new one after demo reset. */
  sessionId: string;
  currentMandateId: string | null;
  currentOrderId: string | null;
  demoToolbarOpen: boolean;
  setMandate: (id: string | null) => void;
  setOrder: (id: string | null) => void;
  toggleDemoToolbar: () => void;
  resetSession: () => void;
};

export const useUi = create<UiState>()((set) => ({
  sessionId: newSessionId(),
  currentMandateId: null,
  currentOrderId: null,
  demoToolbarOpen: false,
  setMandate: (currentMandateId) => set({ currentMandateId }),
  setOrder: (currentOrderId) => set({ currentOrderId }),
  toggleDemoToolbar: () =>
    set((s) => ({ demoToolbarOpen: !s.demoToolbarOpen })),
  resetSession: () =>
    set({
      sessionId: newSessionId(),
      currentMandateId: null,
      currentOrderId: null,
    }),
}));
