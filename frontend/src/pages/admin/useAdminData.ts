import { useCallback, useEffect, useState } from "react";
import { sessionFetch } from "../../lib/supabase";
import { API_BASE_URL } from "../domain-expert/constants";

export async function adminRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await sessionFetch(`${API_BASE_URL}/api/admin/${path}`, init).catch((error: unknown) => {
    // fetch() throws a TypeError when the server can't be reached; an expired session has its own message.
    throw error instanceof TypeError ? new Error("The server can't be reached. Check your connection and try again.") : error;
  });
  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail;
    throw new Error(typeof detail === "string" ? detail : `This page could not be loaded (error ${response.status}).`);
  }
  return response.json();
}

/** Loads an admin page's data. Numbers for an earlier choice are cleared, so they never show under the new one. */
export function useAdminData<T>(path: string) {
  const [state, setState] = useState<{ path: string; data?: T; error?: string } | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let current = true;
    adminRequest<T>(path)
      .then((data) => { if (current) setState({ path, data }); })
      .catch((error: Error) => { if (current) setState({ path, error: error.message }); });
    return () => { current = false; };
  }, [path, attempt]);

  const reload = useCallback(() => { setState(null); setAttempt((n) => n + 1); }, []);
  const settled = state?.path === path ? state : null;
  return { data: settled?.data, error: settled?.error, reload };
}
