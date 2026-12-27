import { sessionHeaders } from "../../../lib/supabase";
import { API_BASE_URL } from "../../domain-expert/constants";
import type { ActionPlanPreferences } from "./types";

// Every call sends the Supabase session token; server-api takes the user from it (user_id must match it).

export type GenerateActionPlanRequest = {
  assessmentId: string;
  userId: string;
  regenerate?: boolean;
  preferences?: ActionPlanPreferences;
};

async function errorFrom(response: Response, fallback: string) {
  const body = await response.json().catch(() => null);
  return new Error(typeof body?.detail === "string" ? body.detail : fallback);
}

export async function generateActionPlan({
  assessmentId,
  userId,
  regenerate = false,
  preferences,
}: GenerateActionPlanRequest) {
  const response = await fetch(`${API_BASE_URL}/api/action-plans/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(await sessionHeaders()) },
    body: JSON.stringify({
      assessment_id: assessmentId,
      user_id: userId,
      regenerate,
      preferences: preferences ?? null,
    }),
  });

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? ` ${body.detail}` : "";
    throw new Error(`Unable to generate action plan.${detail}`);
  }

  return response.json();
}

export async function fetchActionPlan({
  assessmentId,
  userId,
}: {
  assessmentId: string;
  userId: string;
}) {
  const response = await fetch(
    `${API_BASE_URL}/api/action-plans/assessment/${encodeURIComponent(assessmentId)}?user_id=${encodeURIComponent(userId)}`,
    { headers: await sessionHeaders() },
  );

  if (response.status === 404) {
    return null;
  }

  if (!response.ok) {
    throw new Error("Unable to load action plan.");
  }

  return response.json();
}

/** Replace one action with an AI-written alternative for the same risk factor. Returns the updated plan. */
export async function swapActionItem(planId: string, itemId: string, userId: string) {
  const response = await fetch(
    `${API_BASE_URL}/api/action-plans/${encodeURIComponent(planId)}/items/${encodeURIComponent(itemId)}/swap`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(await sessionHeaders()) },
      body: JSON.stringify({ user_id: userId }),
    },
  );
  if (!response.ok) throw await errorFrom(response, "Unable to swap this action.");
  return response.json();
}

/** Remove one action from the plan (a plan keeps at least one). Returns the updated plan. */
export async function removeActionItem(planId: string, itemId: string, userId: string) {
  const response = await fetch(
    `${API_BASE_URL}/api/action-plans/${encodeURIComponent(planId)}/items/${encodeURIComponent(itemId)}?user_id=${encodeURIComponent(userId)}`,
    { method: "DELETE", headers: await sessionHeaders() },
  );
  if (!response.ok) throw await errorFrom(response, "Unable to remove this action.");
  return response.json();
}

/** The patient has no doctor yet, so they have to choose who reviews the plan (409 from request-review). */
export class ChooseClinicianError extends Error {}

/** "Ask my doctor to review": idempotent. A patient without a doctor passes the clinician they chose. Returns the plan. */
export async function requestReview(planId: string, doctorId?: string) {
  const response = await fetch(`${API_BASE_URL}/api/action-plans/${encodeURIComponent(planId)}/request-review`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(await sessionHeaders()) },
    body: JSON.stringify(doctorId ? { doctor_id: doctorId } : {}),
  });
  if (response.status === 409 && !doctorId) throw new ChooseClinicianError("Choose a clinician first.");
  if (response.status === 401) throw new Error("Your session has expired. Sign in again.");
  if (!response.ok) throw await errorFrom(response, "Unable to ask for a review. Please try again.");
  return response.json();
}
