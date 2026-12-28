import { sessionHeaders } from "../../lib/supabase";
import { API_BASE_URL } from "./constants";
import type {
  AssessmentDetail,
  AssessmentFilters,
  AssessmentListItem,
  AssessmentRunResponse,
  EstimateContext,
  FeatureKey,
  GlobalShapExplanation,
  HistoryKey,
  MeasurementInput,
  ModelAgreement,
  ModelKey,
  ModelPerformance,
  ModelSummary,
  Overview,
  Patient,
  PatientDetail,
  PatientListItem,
  PredictionResult,
  Prefill,
  Review,
  ReviewInput,
} from "./types";

export class ApiError extends Error {
  details: string[];

  constructor(message: string, details: string[] = []) {
    super(message);
    this.details = details;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers, ...await sessionHeaders() },
    });
  } catch {
    throw new ApiError("Cannot reach the API. Check that server-api is running.");
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    // FastAPI validation errors are objects with `msg`; our own 422s are string lists.
    const details: string[] = Array.isArray(detail)
      ? detail.map((item: unknown) => (typeof item === "string" ? item : (item as { msg?: string })?.msg ?? String(item)))
      : typeof detail === "string"
        ? [detail]
        : [];
    throw new ApiError(details[0] ?? `Request failed (${response.status}).`, details);
  }

  return response.json() as Promise<T>;
}

const query = (params: Record<string, string | undefined>) =>
  new URLSearchParams(Object.entries(params).filter((entry): entry is [string, string] => Boolean(entry[1]))).toString();

export const clinicianApi = {
  overview: (clinicianId: string) =>
    request<Overview>(`/api/clinician/overview?${query({ clinician_id: clinicianId })}`),

  listAssessments: (clinicianId: string, filters: AssessmentFilters = {}) =>
    request<{ items: AssessmentListItem[] }>(
      `/api/clinician/assessments?${query({
        clinician_id: clinicianId,
        status: filters.status,
        limit: filters.limit?.toString(),
        offset: filters.offset?.toString(),
        risk_level: filters.risk_level,
        patient_case_id: filters.patient_case_id,
        unlinked: filters.unlinked ? "true" : undefined,
        q: filters.q,
      })}`,
    ).then((body) => body.items),

  runQuickAssessment: (clinicianId: string, features: Record<FeatureKey, number>, visitLabel?: string) =>
    request<AssessmentRunResponse>("/api/clinician/assessments", {
      method: "POST",
      body: JSON.stringify({ clinician_id: clinicianId, features, visit_label: visitLabel }),
    }),

  linkAssessment: (clinicianId: string, resultId: string, patientCaseId: string) =>
    request<{ assessment: AssessmentDetail }>(`/api/clinician/assessments/${resultId}/link`, {
      method: "POST",
      body: JSON.stringify({ clinician_id: clinicianId, patient_case_id: patientCaseId }),
    }).then((body) => body.assessment),

  agreement: (clinicianId: string, resultId: string) =>
    request<{ agreement: ModelAgreement }>(
      `/api/clinician/assessments/${resultId}/agreement?${query({ clinician_id: clinicianId })}`,
    ).then((body) => body.agreement),

  context: (clinicianId: string, resultId: string) =>
    request<{ context: EstimateContext }>(
      `/api/clinician/assessments/${resultId}/context?${query({ clinician_id: clinicianId })}`,
    ).then((body) => body.context),

  explain: (clinicianId: string, resultId: string, modelName: ModelKey) =>
    request<{ prediction: PredictionResult }>(`/api/clinician/assessments/${resultId}/explain`, {
      method: "POST",
      body: JSON.stringify({ clinician_id: clinicianId, model_name: modelName }),
    }).then((body) => body.prediction),

  listPatients: (clinicianId: string, q?: string, archived = false) =>
    request<{ items: PatientListItem[] }>(
      `/api/clinician/patients?${query({ clinician_id: clinicianId, q, archived: archived ? "true" : undefined })}`,
    ).then((body) => body.items),

  archivePatient: (clinicianId: string, patientCaseId: string, reason: string) =>
    request<{ patient: Patient }>(`/api/clinician/patients/${patientCaseId}/archive`, {
      method: "POST",
      body: JSON.stringify({ clinician_id: clinicianId, reason }),
    }).then((body) => body.patient),

  restorePatient: (clinicianId: string, patientCaseId: string) =>
    request<{ patient: Patient }>(`/api/clinician/patients/${patientCaseId}/restore`, {
      method: "POST",
      body: JSON.stringify({ clinician_id: clinicianId }),
    }).then((body) => body.patient),

  createPatient: (
    clinicianId: string,
    payload: {
      patient_reference_id?: string;
      display_name?: string;
      date_of_birth?: string;
      history_source: "clinician" | "self_reported";
    } & Partial<Record<HistoryKey, number>>,
  ) =>
    request<{ patient: Patient }>("/api/clinician/patients", {
      method: "POST",
      body: JSON.stringify({ clinician_id: clinicianId, ...payload }),
    }).then((body) => body.patient),

  setDateOfBirth: (clinicianId: string, patientCaseId: string, dateOfBirth: string) =>
    request<{ patient: Patient }>(`/api/clinician/patients/${patientCaseId}`, {
      method: "PATCH",
      body: JSON.stringify({ clinician_id: clinicianId, date_of_birth: dateOfBirth }),
    }).then((body) => body.patient),

  patient: (clinicianId: string, patientCaseId: string) =>
    request<PatientDetail>(`/api/clinician/patients/${patientCaseId}?${query({ clinician_id: clinicianId })}`),

  prefill: (clinicianId: string, patientCaseId: string) =>
    request<Prefill>(`/api/clinician/patients/${patientCaseId}/prefill?${query({ clinician_id: clinicianId })}`),

  runAssessment: (
    clinicianId: string,
    patientCaseId: string,
    payload: {
      submission_id: string;
      measurement?: MeasurementInput;
      history?: Partial<Record<HistoryKey, number>>;
      visit_label?: string;
      model_name?: ModelKey;
    },
  ) =>
    request<AssessmentRunResponse>(`/api/clinician/patients/${patientCaseId}/assessments`, {
      method: "POST",
      body: JSON.stringify({ clinician_id: clinicianId, ...payload }),
    }),

  assessment: (clinicianId: string, resultId: string) =>
    request<{ assessment: AssessmentDetail }>(
      `/api/clinician/assessments/${resultId}?${query({ clinician_id: clinicianId })}`,
    ).then((body) => body.assessment),

  markEnteredInError: (clinicianId: string, resultId: string, reason: string) =>
    request<{ assessment: AssessmentDetail }>(`/api/clinician/assessments/${resultId}/entered-in-error`, {
      method: "POST",
      body: JSON.stringify({ clinician_id: clinicianId, reason }),
    }).then((body) => body.assessment),

  review: (clinicianId: string, resultId: string, payload: ReviewInput) =>
    request<{ review: Review }>(`/api/clinician/assessments/${resultId}/review`, {
      method: "PUT",
      body: JSON.stringify({ clinician_id: clinicianId, ...payload }),
    }).then((body) => body.review),
};

export const modelApi = {
  list: () => request<{ items: ModelSummary[]; default_model: ModelKey }>("/api/admin/models"),
  metrics: (modelName: ModelKey) => request<ModelPerformance>(`/api/models/${modelName}/metrics`),
  globalShap: (modelName: ModelKey) => request<GlobalShapExplanation>(`/api/models/${modelName}/global-shap`),
  allMetrics: () => request<{ metrics: ModelPerformance[] }>("/api/models/metrics").then((body) => body.metrics),
};
