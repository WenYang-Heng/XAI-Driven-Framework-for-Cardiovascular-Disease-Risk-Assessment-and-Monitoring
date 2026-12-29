import { useCallback, useEffect, useState } from "react";
import { listApplications } from "../../lib/expertApplications";

/** How many people are waiting for clinician access, for the menu and the overview. `reload` after a decision. */
export function usePendingRequests() {
  const [state, setState] = useState<{ data?: number; error?: string }>({});
  const reload = useCallback(() => {
    listApplications()
      .then((rows) => setState({ data: rows.filter((row) => row.status === "pending").length }))
      .catch((error: Error) => setState({ error: error.message }));
  }, []);
  useEffect(reload, [reload]);
  return { ...state, reload };
}
