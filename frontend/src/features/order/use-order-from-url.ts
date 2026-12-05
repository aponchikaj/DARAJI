import { useEffect } from "react";
import { useSearchParams } from "react-router";

import { useUi } from "@/store/ui";

/** After the TBC page the backend redirects to /?order=<id>: select that order. */
export function useOrderFromUrl() {
  const [params, setParams] = useSearchParams();
  const setOrder = useUi((s) => s.setOrder);
  const id = params.get("order");
  useEffect(() => {
    if (!id) return;
    setOrder(id);
    setParams({}, { replace: true });
  }, [id, setOrder, setParams]);
}
