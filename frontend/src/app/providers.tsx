import { QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";

import { createQueryClient } from "@/api/queryClient";
import { watchUserChange } from "@/api/session-cache";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { startAuth } from "@/features/auth/session";
import { syncUiAcrossTabs } from "@/store/ui";

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(createQueryClient);
  useEffect(syncUiAcrossTabs, []);
  useEffect(startAuth, []);
  // sign out / account switch: drop the previous user's cached lists and local chat
  useEffect(() => watchUserChange(client), [client]);
  return (
    <QueryClientProvider client={client}>
      <TooltipProvider delayDuration={200}>
        {children}
        <Toaster richColors position="top-center" />
      </TooltipProvider>
    </QueryClientProvider>
  );
}
