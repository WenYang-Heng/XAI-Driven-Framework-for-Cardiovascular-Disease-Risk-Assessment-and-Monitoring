import { API_BASE_URL } from "../pages/domain-expert/constants";
import { sessionHeaders } from "./supabase";

/** Notes a sign-in or sign-out in the admin's activity log. Signing in or out never waits long for it or fails with it. */
export async function recordSignIn(event: "login" | "logout") {
  try {
    await fetch(`${API_BASE_URL}/api/activity/${event}`, {
      method: "POST", headers: await sessionHeaders(), signal: AbortSignal.timeout(2000),
    });
  } catch {
    // The log is a record, not a gate.
  }
}
