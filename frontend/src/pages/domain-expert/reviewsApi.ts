import { sessionHeaders } from "../../lib/supabase";
import { API_BASE_URL } from "./constants";

/**
 * Clinician review of patients' action plans (server-api routers/clinician_action_plans.py; stage 5,
 * docs/action-plan-clinician-review.md). Every call sends the Supabase session token; server-api checks the
 * clinician role and that the signed-in doctor is the patient's assigned doctor.
 */

export type ReviewStatus = "not_reviewed" | "reviewed" | "reviewed_with_changes" | "please_book_visit";
export type QueueStatus = ReviewStatus;
export type QueuePriority = "urgent" | "high_risk" | "routine";
export type ReasonCode = "wrong_factor" | "wrong_number" | "unsafe" | "doesnt_fit" | "too_generic";
export type Verdict = "ok" | "edited" | "removed" | "added";
export type Pillar = "exercise" | "diet" | "habits";
export type ExerciseClearance = "moderate" | "light" | "none";
export type Weekday = "monday" | "tuesday" | "wednesday" | "thursday" | "friday" | "saturday" | "sunday";

export type QueueEntry = {
  action_plan_id: string;
  patient_id: string;
  patient_name: string;
  assessment_id?: string | null;
  title?: string | null;
  risk_category?: string | null;
  priority: QueuePriority;
  review_status: ReviewStatus;
  review_flags: string[];
  modified_since_review: boolean;
  requested_at?: string | null;
  created_at?: string | null;
};

export type ReviewGoal = { target: string; sessions_per_week: number; suggested_days: Weekday[] };

export type ReviewItem = {
  action_item_id: string;
  title: string;
  reason?: string | null;
  next_step?: string | null;
  barrier_plan?: string | null;
  measure?: string | null;
  timeframe?: string | null;
  specific_examples?: string[];
  priority?: string | null;
  pillar: Pillar;
  factor_key: string;
  goal?: ReviewGoal | null;
  source: "ai" | "template" | "doctor";
  locked: boolean;
  template_id?: string | null;
  guideline_sources?: { source_name: string; page?: number | null; section?: string | null }[];
  driver?: { rank: number; label: string } | null;
  /** Other risk factors this action also addresses (factor keys). */
  also_covers?: string[];
};

export type DoctorLimits = {
  exercise_clearance?: ExerciseClearance | null;
  clearance_suspended?: boolean;
  review_flags?: string[];
  acknowledged_safety_flags?: string[];
  why?: string[];
};

export type ReviewPlanConstraints = {
  exercise: {
    max_sessions_per_week: number;
    max_minutes_per_session: number;
    restricted: boolean;
    allowed?: boolean;
    restricted_reason?: string | null;
    screening_flags?: string[];
  };
  why: string[];
  doctor?: DoctorLimits | null;
};

export type ReviewPlan = {
  action_plan_id: string;
  title?: string | null;
  created_at?: string | null;
  items: ReviewItem[];
  preferences?: {
    time_per_day?: string;
    readiness?: string;
    main_barriers?: string[];
    diets?: string[];
    screening?: Record<string, boolean> | null;
    takes_prescribed_medicine?: boolean | null;
  } | null;
  constraints?: ReviewPlanConstraints | null;
  review: {
    status: ReviewStatus;
    modified_since_review: boolean;
    requested_at?: string | null;
    flags: string[];
    reviewed_at?: string | null;
    reviewed_by?: string | null;
    note_to_patient?: string | null;
    clearance_suspended: boolean;
  };
};

export type CareDirective = {
  exercise_clearance: ExerciseClearance | null;
  acknowledged_safety_flags: string[];
  max_minutes: number | null;
  max_sessions: number | null;
  clinical_diet_tags: string[];
  foods_to_avoid: string[];
  diet_focus: string[];
  topics_include: string[];
  topics_exclude: string[];
  follow_up_timing: string | null;
  doctor_note: string | null;
};

export type SavedCareDirective = CareDirective & { updated_at?: string | null; created_at?: string | null };

export type ItemFeedback = {
  feedback_id?: string;
  action_item_id: string;
  verdict: Verdict;
  reason_codes?: ReasonCode[];
  comment?: string | null;
  before_json?: Partial<ReviewItem> | null;
  after_json?: Partial<ReviewItem> | null;
  created_at?: string | null;
};

export type PlanReviewRecord = {
  status: ReviewStatus;
  note_to_patient?: string | null;
  reviewed_at?: string | null;
};

export type ReviewDetail = {
  action_plan: ReviewPlan;
  patient: { patient_id: string; full_name: string };
  assessment: {
    assessment_id?: string | null;
    risk_score?: number | null;
    risk_category?: string | null;
    confidence_level?: string | null;
    missing_inputs?: string[] | null;
    assessed_at?: string | null;
    created_at?: string | null;
  };
  assessment_input: Record<string, unknown>;
  risk_factors: { key: string; label: string; detail?: string | null; driver_rank?: number | null }[];
  care_directive: SavedCareDirective | null;
  latest_review: PlanReviewRecord | null;
  feedback: ItemFeedback[];
};

/** An action's text and goal as the doctor writes it; on edit, only changed fields are sent. */
export type ItemFields = {
  title?: string;
  reason?: string;
  next_step?: string;
  barrier_plan?: string;
  goal?: ReviewGoal;
  pillar?: Pillar;
};

export type Feedback = { reason_codes: ReasonCode[]; comment?: string };

export class ReviewApiError extends Error {
  status: number;
  /** Safety-check issues from a 422 on a doctor's item. */
  issues: string[];

  constructor(message: string, status: number, issues: string[] = []) {
    super(message);
    this.status = status;
    this.issues = issues;
  }
}

const STATUS_MESSAGES: Record<number, string> = {
  401: "Your session has expired. Sign in again.",
  403: "Only this patient's assigned doctor can do this.",
  404: "This plan or action no longer exists. Go back to the queue and reload.",
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers, ...(await sessionHeaders()) },
    });
  } catch {
    throw new ReviewApiError("Cannot reach the API. Check that server-api is running.", 0);
  }
  if (response.ok) return response.json() as Promise<T>;

  const body = await response.json().catch(() => null);
  const detail = body?.detail;
  // Our 422 for a doctor's item is {message, issues}; FastAPI validation errors are a list of {msg}.
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    throw new ReviewApiError(String(detail.message ?? "This action was not saved."), response.status, detail.issues ?? []);
  }
  if (Array.isArray(detail)) {
    const issues = detail.map((item: { msg?: string; loc?: unknown[] }) => `${(item.loc ?? []).slice(1).join(".")}: ${item.msg ?? ""}`);
    throw new ReviewApiError("Some values are not valid.", response.status, issues);
  }
  const message = STATUS_MESSAGES[response.status] ?? (typeof detail === "string" ? detail : `Request failed (${response.status}).`);
  throw new ReviewApiError(response.status === 409 && typeof detail === "string" ? detail : message, response.status);
}

const plan = (id: string) => `/api/clinician/action-plans/${encodeURIComponent(id)}`;

export const reviewsApi = {
  queue: (status: QueueStatus = "not_reviewed") =>
    request<{ plans: QueueEntry[] }>(`/api/clinician/action-plans?status=${status}`).then((body) => body.plans),
  detail: (planId: string) => request<ReviewDetail>(plan(planId)),
  submitReview: (planId: string, status: Exclude<ReviewStatus, "not_reviewed">, noteToPatient: string) =>
    request<ReviewDetail>(`${plan(planId)}/review`, {
      method: "POST",
      body: JSON.stringify({ status, note_to_patient: noteToPatient.trim() || null }),
    }),
  addItem: (planId: string, fields: ItemFields & { title: string; next_step: string; pillar: Pillar }, feedback: Feedback) =>
    request<ReviewDetail>(`${plan(planId)}/items`, { method: "POST", body: JSON.stringify({ ...fields, ...feedback }) }),
  editItem: (planId: string, itemId: string, fields: ItemFields, feedback: Feedback) =>
    request<ReviewDetail>(`${plan(planId)}/items/${encodeURIComponent(itemId)}`, {
      method: "PATCH",
      body: JSON.stringify({ ...fields, ...feedback }),
    }),
  /** Reason codes and comment go in the query string (DELETE has no body). */
  removeItem: (planId: string, itemId: string, feedback: Feedback) => {
    const query = new URLSearchParams();
    feedback.reason_codes.forEach((code) => query.append("reason_codes", code));
    if (feedback.comment?.trim()) query.set("comment", feedback.comment.trim());
    return request<ReviewDetail>(`${plan(planId)}/items/${encodeURIComponent(itemId)}?${query}`, { method: "DELETE" });
  },
  getDirective: (patientId: string) =>
    request<{ care_directive: SavedCareDirective | null }>(`/api/clinician/patients/${encodeURIComponent(patientId)}/care-directives`).then(
      (body) => body.care_directive,
    ),
  saveDirective: (patientId: string, directive: CareDirective) =>
    request<{ care_directive: SavedCareDirective }>(`/api/clinician/patients/${encodeURIComponent(patientId)}/care-directives`, {
      method: "PUT",
      body: JSON.stringify(directive),
    }).then((body) => body.care_directive),
};
