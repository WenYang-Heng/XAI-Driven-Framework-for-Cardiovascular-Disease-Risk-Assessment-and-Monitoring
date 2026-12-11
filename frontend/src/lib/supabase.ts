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

export function workspaceRole(role: unknown) {
  return role === "DOMAIN_EXPERT" ? "domain-expert" : role === "ADMIN" ? "admin" : "general-user";
}
