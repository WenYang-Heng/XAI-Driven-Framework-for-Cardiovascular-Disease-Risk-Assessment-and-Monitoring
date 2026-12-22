import { createClient } from "@supabase/supabase-js";

const supabaseUrl = import.meta.env.VITE_SUPABASE_URL as string | undefined;
const supabasePublishableKey = (
  import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY ??
  import.meta.env.VITE_SUPABASE_ANON_KEY
) as string | undefined;

export const supabase =
  supabaseUrl && supabasePublishableKey
    ? createClient(supabaseUrl, supabasePublishableKey)
    : null;

export const supabaseConfigured = Boolean(supabase);


export async function sessionHeaders(): Promise<Record<string, string>> {
  const session = (await supabase?.auth.getSession())?.data.session;
  return session ? { Authorization: `Bearer ${session.access_token}` } : {};
}

/** The session could not be renewed: the patient has to sign in again. */
export class SessionExpiredError extends Error {
  constructor() {
    super("Your session has expired. Please sign in again.");
  }
}

/**
 * fetch() with the session token. A 401 refreshes the session once and retries; if the session cannot be renewed it
 * throws SessionExpiredError. A rejected request is never sent again without its token.
 */
export async function sessionFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const send = (auth: Record<string, string>) =>
    fetch(url, { ...init, headers: { ...(init.headers as Record<string, string> | undefined), ...auth } });

  const response = await send(await sessionHeaders());
  if (response.status !== 401) return response;

  const refreshed = await supabase?.auth.refreshSession().catch(() => null);
  const token = refreshed?.data.session?.access_token;
  if (token) {
    const retried = await send({ Authorization: `Bearer ${token}` });
    if (retried.status !== 401) return retried;
  }
  throw new SessionExpiredError();
}

export function workspaceRole(role: unknown) {
  return role === "DOMAIN_EXPERT" ? "domain-expert" : role === "ADMIN" ? "admin" : "general-user";
}
