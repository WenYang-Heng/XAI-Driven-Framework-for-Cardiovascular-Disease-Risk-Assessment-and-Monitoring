import { supabase } from "./supabase";

export type ApplicationDecision = "approved" | "rejected";
export type ExpertApplication = {
  user_id: string;
  full_name: string;
  email: string;
  status: "pending" | ApplicationDecision;
  requested_at: string;
  reviewed_at: string | null;
};

// RLS grants each applicant their own row. Only a current administrator can
// see other applications or change a pending decision. The reviewer is set by SQL.
function applications() {
  if (!supabase) throw new Error("Sign in to check applications.");
  return supabase.from("domain_expert_applications");
}

const fields = "user_id,full_name,email,status,requested_at,reviewed_at";

export async function applicationStatus(userId: string): Promise<ExpertApplication["status"]> {
  const { data, error } = await applications().select("status").eq("user_id", userId).maybeSingle();
  if (error || !data) throw new Error("We couldn't confirm your request. Try again or contact your administrator.");
  return data.status;
}

export async function listApplications(): Promise<ExpertApplication[]> {
  const { data, error } = await applications().select(fields).order("requested_at", { ascending: false });
  if (error) throw new Error("Could not load applications. Refresh the list or sign in again.");
  return data;
}

export async function reviewApplication(userId: string, decision: ApplicationDecision): Promise<ExpertApplication> {
  const { data, error } = await applications().update({ status: decision })
    .eq("user_id", userId).eq("status", "pending").select(fields).maybeSingle();
  if (error) {
    if (error.code === "P0001") throw new Error("This account has changed. Verify the applicant before proceeding.");
    throw new Error("Could not confirm the decision. Refresh the list before trying again.");
  }
  if (!data || data.status !== decision) {
    throw new Error("This request is no longer available to review. Refresh the list.");
  }
  return data;
}
