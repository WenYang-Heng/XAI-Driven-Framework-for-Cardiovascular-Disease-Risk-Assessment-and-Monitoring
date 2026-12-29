import { useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowRight,
  Bell,
  CalendarDays,
  ClipboardList,
  HeartPulse,
  LogOut,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { Card, CardHeader } from "../../components/ui/Card";
import { API_BASE_URL } from "../domain-expert/constants";
import { ExpertApplicationNotice } from "./ExpertApplicationNotice";
import { ActionPlanPage } from "./action-plan/ActionPlanPage";
import { AppointmentsPage } from "./appointments/AppointmentsPage";
import type { FollowUpRequest } from "./appointments/components/BookingWizard";
import { sessionFetch } from "../../lib/supabase";
import { getMyDoctor } from "../../lib/appointments/appointmentsService";
import type { ChatAction } from "./chatbot/chatPersonalisation";
import { AssessmentHistoryPage, type AssessmentHistoryItem, type PatientExplanation, type XaiTopFactor } from "./assessment-history/AssessmentHistoryPage";
import { cholesterolCategoryFor } from "./assessment/assessmentModel";
import type { AssessmentForm } from "./assessment/assessmentModel";
import { checkInFrom, checkInPayload, emptyCheckIn, type Questions } from "./assessment/checkIn";
import { RiskAssessment as PatientRiskAssessment } from "./assessment/RiskAssessment";
import { TEHRAN_METHOD } from "./risk-explorer/comparison";
import { tehranOf } from "./risk-explorer/tehranResult";
import { ChatbotContextProvider, useChatbotContext, type ChatbotPageContext } from "./chatbot/ChatbotContext";
import { VirtualCareChatbot } from "./chatbot/VirtualCareChatbot";
import { RemindersPage } from "./reminders/RemindersPage";
import { ReminderNotifier } from "./reminders/ReminderNotifier";
import { fetchReminders, type ReminderRecord } from "./reminders/reminderApi";

type PatientTab =
  | "assessment"
  | "risk"
  | "action"
  | "reminders"
  | "appointments"
  | "navigator";

type StatusTone = "green" | "amber" | "red";

type RiskCategory = {
  label: string;
  tone: StatusTone;
};

type NavItem = {
  id: PatientTab;
  label: string;
  icon: LucideIcon;
};

type RiskFactor = {
  name: string;
  type: "Modifiable" | "Non-modifiable";
  impact: string;
  description: string;
  action: string;
  importance?: number;
  method?: string;
  supportingMethod?: string;
  consistencyNote?: string;
  direction?: "increased_risk" | "decreased_risk";
};

type PatientPrediction = {
  /** Null when no percentage applies; the level is null too without enough data. */
  risk_score: number | null;
  risk_level: "low" | "moderate" | "high" | null;
  confidence_level: "low" | "medium" | "high" | null;
  prediction_method: string;
  estimated_inputs: {
    systolic_bp?: number | null;
    total_cholesterol?: number | null;
  };
  missing_inputs: string[];
  explanation: PatientExplanation;
};

type CurrentUser = {
  id?: string;
  fullName?: string;
  email?: string;
  expertRequested?: boolean;
};

const navItems: NavItem[] = [
  { id: "risk", label: "Risk Explorer", icon: HeartPulse },
  { id: "action", label: "Action Plan", icon: ClipboardList },
  { id: "reminders", label: "Reminders", icon: Bell },
  { id: "appointments", label: "Appointments", icon: CalendarDays },
];

/** The model decides the band (the FasterRisk score and the older models use different cut-offs). */
function categoryFromLevel(level: "low" | "moderate" | "high" | null): RiskCategory {
  if (level === null) return { label: "Not enough data", tone: "amber" };
  if (level === "high") return { label: "High Risk", tone: "red" };
  if (level === "moderate") return { label: "Moderate Risk", tone: "amber" };
  return { label: "Low Risk", tone: "green" };
}

/** Factors of a saved check-in; none without one. */
function buildSavedRiskFactors(explanation: PatientExplanation | undefined): RiskFactor[] {
  if (explanation && !Array.isArray(explanation) && explanation.xai?.top_factors?.length) {
    const increasedRiskFactors = explanation.xai.top_factors.filter((factor) => factor.direction === "increased_risk");
    const displayFactors = increasedRiskFactors.length ? increasedRiskFactors : explanation.xai.top_factors;

    const mappedFactors = displayFactors.map((factor, index) =>
      xaiFactorToRiskFactor(
        factor,
        explanation.xai?.method,
        explanation.xai?.supporting_method,
        index === 0 ? explanation.xai?.consistency_note : undefined,
      ),
    );

    return dedupeRiskFactors(mappedFactors).slice(0, 5);
  }

  // The Tehran model names its reasons itself; without any there is nothing to read out of the summary.
  if (tehranOf(explanation)) return [];

  const messages = Array.isArray(explanation) ? explanation : explanation?.summary;
  const usableMessages = (messages ?? [])
    .filter((message) => message && !message.toLowerCase().includes("not a medical diagnosis"))
    .slice(0, 4);

  const mappedFactors: RiskFactor[] = usableMessages
    .map((message): RiskFactor => {
      const name = factorNameFromPlainLanguage(message);
      return {
        name,
        type: name === "Age" ? "Non-modifiable" : "Modifiable",
        impact: "Assessment factor",
        description: message,
        action: actionFromFactorName(name),
      };
    })
    .filter((factor) => factor.name !== "Model Factor");

  return dedupeRiskFactors(mappedFactors);
}

function dedupeRiskFactors(factors: RiskFactor[]) {
  const seen = new Set<string>();
  return factors.filter((factor) => {
    const key = factor.name.toLowerCase();
    if (seen.has(key)) {
      return false;
    }
    seen.add(key);
    return true;
  });
}

function xaiFactorToRiskFactor(
  factor: XaiTopFactor,
  method?: string,
  supportingMethod?: string,
  consistencyNote?: string,
): RiskFactor {
  const name = factorLabel(factor);
  const displayMethod = method ? methodLabelForXai(method) : "XAI";
  return {
    name,
    type: factor.modifiable === false || factor.feature === "age_years" ? "Non-modifiable" : "Modifiable",
    impact: `${displayMethod} factor`,
    description: factor.plain_language,
    action: actionFromFactorName(name),
    importance: method === "SCORE_CARD" ? undefined : importancePercent(factor),
    method: displayMethod,
    supportingMethod,
    consistencyNote,
    direction: factor.direction,
  };
}

function factorLabel(factor: XaiTopFactor) {
  if (factor.feature === "ap_hi" || factor.feature === "ap_lo") {
    return "Blood Pressure";
  }
  return factor.user_friendly_label;
}

function importancePercent(factor: XaiTopFactor) {
  return factor.importance_percentage ?? Math.round(factor.importance * 1000) / 10;
}

function methodLabelForXai(method: string) {
  if (method === "FEATURE_IMPORTANCE") return "Feature importance";
  if (method === "COEFFICIENT") return "Model coefficient";
  if (method === "FALLBACK") return "Model fallback";
  if (method === "SCORE_CARD") return "Risk score";
  return method;
}

function factorNameFromPlainLanguage(message: string) {
  const lower = message.toLowerCase();
  if (lower.includes("systolic") || lower.includes("diastolic") || lower.includes("blood pressure")) return "Blood Pressure";
  if (lower.includes("cholesterol")) return "Cholesterol level";
  if (lower.includes("blood sugar") || lower.includes("glucose")) return "Blood sugar level";
  if (lower.includes("physical activity") || lower.includes("activity")) return "Physical activity";
  if (lower.includes("smoking")) return "Smoking status";
  if (lower.includes("bmi") || lower.includes("weight")) return "Weight category / BMI";
  if (lower.includes("age")) return "Age";
  if (lower.includes("alcohol")) return "Alcohol intake";
  return "Model Factor";
}

function actionFromFactorName(name: string) {
  const actions: Record<string, string> = {
    "Blood Pressure": "Monitor blood pressure and reduce salty foods where possible.",
    "Systolic blood pressure": "Monitor blood pressure and reduce salty foods where possible.",
    "Diastolic blood pressure": "Monitor blood pressure and reduce salty foods where possible.",
    "Cholesterol level": "Choose more fibre-rich foods and follow up on cholesterol testing if needed.",
    "Blood sugar level": "Use glucose readings from health checks and discuss unclear values with a healthcare professional.",
    "Physical activity": "Start with regular light movement, such as walking, and increase gradually.",
    "Smoking status": "Consider a smoking reduction or cessation plan with proper support.",
    "Weight category / BMI": "Focus on gradual, sustainable changes in activity and food choices.",
    Age: "Focus on modifiable factors such as blood pressure, activity, smoking, and monitoring.",
    Sex: "Focus on modifiable factors and regular monitoring.",
    "Alcohol intake": "Keep alcohol intake moderate and follow health professional guidance.",
  };
  return actions[name] ?? "Review this factor and consider a practical next step.";
}

function bmi(form: AssessmentForm) {
  return form.weightKg / ((form.heightCm / 100) ** 2);
}

function glucoseCategory(form: AssessmentForm) {
  if (form.glucoseInputType === "exact") {
    if (form.glucose >= 126) return "well_above_normal";
    if (form.glucose >= 100) return "above_normal";
    return "normal";
  }
  if (form.glucoseInputType === "category") {
    return form.glucoseCategory;
  }
  return "normal";
}

function formToPatientAssessmentPayload(form: AssessmentForm, userId: string) {
  return {
    user_id: userId,
    age: form.age,
    sex: form.sex,
    height_cm: form.heightCm,
    bp_input_type: form.bpInputType,
    systolic_bp: form.bpInputType === "exact" ? form.systolicBp : null,
    diastolic_bp: form.bpInputType === "exact" ? form.diastolicBp : null,
    bp_category: null,
    cholesterol_input_type: form.cholesterolInputType === "unknown" ? "unknown" : "category",
    total_cholesterol: null,
    cholesterol_category: form.cholesterolInputType === "unknown" ? null : form.cholesterolCategory,
    glucose_category: form.glucoseInputType === "unknown" ? "unknown" : form.glucoseCategory,
    diabetes_history: "unsure",
    smoking_status: form.smoking,
    cigarettes_per_day: form.smoking === "yes" ? form.cigarettesPerDay : null,
    diagnosed_hypertension: form.diagnosedHypertension,
    activity_level: form.activity === "yes" ? "high" : "low",
    weight: form.weightKg,
    weight_category: "unsure",
    alcohol_intake: form.alcoholIntake,
  };
}

/** A first check-in: numbers are empty and test results "Not sure", so no estimate is made from values nobody entered. */
function createAssessmentDraft(): AssessmentForm {
  return {
    ...emptyCheckIn(),
    age: Number.NaN,
    sex: "female",
    heightCm: Number.NaN,
    bpInputType: "exact",
    systolicBp: Number.NaN,
    diastolicBp: Number.NaN,
    bpCategory: "normal",
    diagnosedHypertension: "unsure",
    cholesterolInputType: "unknown",
    cholesterol: Number.NaN,
    cholesterolCategory: "normal",
    glucoseInputType: "unknown",
    glucose: Number.NaN,
    glucoseCategory: "normal",
    smoking: "no",
    cigarettesPerDay: "under_10",
    activity: "yes",
    weightKg: Number.NaN,
    alcoholIntake: "no",
  };
}

/** Which questions the server scores now. Asked again before a new check-in, because it can change while the page is open. */
async function loadQuestions(): Promise<Questions> {
  const response = await sessionFetch(`${API_BASE_URL}/api/patient-assessments/form`);
  if (!response.ok) throw new Error("The assessment can't be opened right now. Please try again in a few minutes.");
  return (await response.json()).risk_model === TEHRAN_METHOD ? TEHRAN_METHOD : "fasterrisk_score_card";
}

async function loadAssessmentHistory(userId: string): Promise<AssessmentHistoryItem[]> {
  const response = await sessionFetch(`${API_BASE_URL}/api/patient-assessments/history/${userId}`);
  if (!response.ok) {
    throw new Error("Unable to load assessment history.");
  }
  const data = await response.json();
  return data.items ?? [];
}

const DELETE_FAILED = "This check-in couldn't be deleted. Please try again in a few minutes.";

async function deletePatientAssessment(assessmentId: string, userId: string): Promise<void> {
  const response = await sessionFetch(`${API_BASE_URL}/api/patient-assessments/${assessmentId}?user_id=${userId}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    throw new Error(DELETE_FAILED);
  }
}

async function loadReminders(userId: string): Promise<ReminderRecord[]> {
  return fetchReminders(userId);
}

function historyItemToPrediction(item: AssessmentHistoryItem): PatientPrediction {
  return {
    risk_score: item.risk_score === null ? null : Number(item.risk_score ?? 0),
    risk_level: item.risk_category,
    confidence_level: item.confidence_level,
    prediction_method: item.prediction_method ?? "patient_screening",
    estimated_inputs: item.estimated_inputs ?? {
      systolic_bp: item.systolic_bp ?? null,
      total_cholesterol: item.total_cholesterol ?? null,
    },
    missing_inputs: item.missing_inputs ?? [],
    explanation: item.explanation ?? [],
  };
}

function historyItemToAssessmentForm(item: AssessmentHistoryItem): AssessmentForm {
  const draft = createAssessmentDraft();
  // A value that was not saved is shown as not entered, never as the form's starting value.
  const saved = (value: unknown) => (value === null || value === undefined ? Number.NaN : Number(value));
  const total = saved(item.total_cholesterol);
  return {
    ...draft,
    age: saved(item.age),
    sex: normalizeSex(item.sex),
    heightCm: saved(item.height_cm),
    weightKg: saved(item.weight),
    bpInputType: normalizeInputType(item.bp_input_type, draft.bpInputType),
    systolicBp: saved(item.systolic_bp),
    diastolicBp: saved(item.diastolic_bp),
    bpCategory: normalizeCategory(item.bp_category, draft.bpCategory),
    cholesterolInputType: normalizeInputType(item.cholesterol_input_type, draft.cholesterolInputType),
    cholesterol: total,
    cholesterolCategory: Number.isNaN(total) ? normalizeCategory(item.cholesterol_category, draft.cholesterolCategory) : cholesterolCategoryFor(total),
    glucoseInputType: item.glucose_category && item.glucose_category !== "unknown" ? "category" : "unknown",
    glucoseCategory: normalizeCategory(item.glucose_category, draft.glucoseCategory),
    smoking: normalizeYesNo(item.smoking_status, "no"),
    cigarettesPerDay: item.cigarettes_per_day === "10_or_more" ? "10_or_more" : "under_10",
    diagnosedHypertension:
      item.diagnosed_hypertension === "yes" || item.diagnosed_hypertension === "no" ? item.diagnosed_hypertension : "unsure",
    activity: item.activity_level === "low" ? "no" : "yes",
    alcoholIntake: normalizeYesNo(item.alcohol_intake, "no"),
  };
}

function normalizeSex(value: AssessmentHistoryItem["sex"]): AssessmentForm["sex"] {
  if (value === "male" || value === 1 || value === "1") {
    return "male";
  }
  return "female";
}

function normalizeInputType(value: unknown, fallback: AssessmentForm["bpInputType"]): AssessmentForm["bpInputType"] {
  return value === "exact" || value === "category" || value === "unknown" ? value : fallback;
}

function normalizeCategory(value: unknown, fallback: AssessmentForm["bpCategory"]): AssessmentForm["bpCategory"] {
  return value === "normal" || value === "above_normal" || value === "well_above_normal" ? value : fallback;
}

function normalizeYesNo(value: unknown, fallback: "yes" | "no"): "yes" | "no" {
  return value === "yes" || value === "no" ? value : fallback;
}

export function PatientDashboard({ currentUser, onLogout }: { currentUser?: CurrentUser | null; onLogout?: () => void }) {
  const [activePage, setActivePage] = useState<PatientTab>("risk");

  // The What-If Simulator page was replaced by what-ifs in the chat: drop its saved scenarios once.
  useEffect(() => {
    clearRetiredSimulatorScenarios();
  }, []);
  const [assessmentStep, setAssessmentStep] = useState(0);
  const [assessment, setAssessment] = useState<AssessmentForm>(() => createAssessmentDraft());
  const [questions, setQuestions] = useState<Questions>("fasterrisk_score_card");
  const [hasAssessment, setHasAssessment] = useState(false);
  const [latestPrediction, setLatestPrediction] = useState<PatientPrediction | null>(null);
  const [latestAssessmentId, setLatestAssessmentId] = useState<string | null>(null);
  const [viewingAssessmentId, setViewingAssessmentId] = useState<string | null>(null);
  const [assessmentHistory, setAssessmentHistory] = useState<AssessmentHistoryItem[]>([]);
  const [reminders, setReminders] = useState<ReminderRecord[]>([]);
  const [assessmentError, setAssessmentError] = useState<string | null>(null);
  /** Shown on the Risk Explorer, where check-ins are started and deleted. */
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [isAssessmentLoading, setIsAssessmentLoading] = useState(false);
  /** The saved results could not be loaded, which is not the same as having none. */
  const [historyFailed, setHistoryFailed] = useState(false);
  const [historyAttempt, setHistoryAttempt] = useState(0);
  const [isAssessmentHistoryLoading, setIsAssessmentHistoryLoading] = useState(Boolean(currentUser?.id));
  const userId = currentUser?.id;
  const [bookingRequest, setBookingRequest] = useState<FollowUpRequest | null>(null);
  const [openReminderForm, setOpenReminderForm] = useState(false);
  const [assignedDoctor, setAssignedDoctor] = useState<string | null>(null);

  // The assigned doctor's name lets the chatbot suggest doctor-specific questions and "Book a session with …".
  useEffect(() => {
    if (!userId) return;
    let active = true;
    getMyDoctor(userId)
      .then((mine) => {
        if (active) setAssignedDoctor(mine?.doctor.full_name ?? null);
      })
      .catch(() => {
        // Appointments unavailable: the chatbot falls back to general prompts.
      });
    return () => {
      active = false;
    };
  }, [userId]);

  const personalizedRiskFactors = useMemo(() => buildSavedRiskFactors(latestPrediction?.explanation), [latestPrediction]);

  /**
   * Which saved result this page shows, for the chatbot. A score is only passed on with a real check-in, and an older one
   * opened from history is marked as past, so the chat never presents it as today's risk.
   */
  const assessmentContext = useMemo(() => {
    if (isAssessmentHistoryLoading) return { assessment_status: "loading" };
    if (historyFailed) return { assessment_status: "unavailable" };
    if (!latestPrediction) return { assessment_status: "none" };
    const shown = assessmentHistory.find((item) => item.assessment_id === latestAssessmentId);
    const isPast = Boolean(shown) && shown !== assessmentHistory[0];
    return {
      assessment_status: isPast ? "past" : "current",
      assessment_date: shown?.assessed_at ?? shown?.created_at ?? null,
      risk_score: latestPrediction.risk_score === null ? null : Math.round(latestPrediction.risk_score * 1000) / 10,
      risk_category: categoryFromLevel(latestPrediction.risk_level).label,
    };
  }, [assessmentHistory, historyFailed, isAssessmentHistoryLoading, latestAssessmentId, latestPrediction]);

  const pageChatbotContext = useMemo<ChatbotPageContext>(() => {
    const topFactors = personalizedRiskFactors.map((factor) => factor.name);
    // Used for data-aware starter questions in the chatbot ("How can I manage …, my #2 risk driver?").
    const modifiableFactors = personalizedRiskFactors.filter((factor) => factor.type === "Modifiable").map((factor) => factor.name);
    const doctor = assignedDoctor ? { assigned_doctor: assignedDoctor } : {};

    if (activePage === "assessment") {
      return {
        page: "assessment_form",
        available_inputs: [
          "age",
          "sex",
          "height and weight",
          "blood pressure",
          "cholesterol",
          "blood glucose",
          "smoking status",
          "physical activity",
          "alcohol intake",
        ],
        unknown_allowed: questions !== TEHRAN_METHOD,
        current_step: assessmentStep,
      };
    }

    if (activePage === "risk") {
      return {
        page: "assessment_result",
        ...assessmentContext,
        confidence_level: latestPrediction?.confidence_level ?? "unknown",
        top_factors: topFactors,
        modifiable_factors: modifiableFactors,
        missing_inputs: latestPrediction?.missing_inputs ?? [],
        explanation: latestPrediction?.explanation ?? [],
        ...doctor,
      };
    }

    if (activePage === "action") {
      return {
        page: "action_plan",
        ...assessmentContext,
        assessment_id: latestAssessmentId ?? assessmentHistory[0]?.assessment_id ?? null,
        top_factors: topFactors,
        modifiable_factors: modifiableFactors,
        ...doctor,
        action_items: personalizedRiskFactors.map((factor) => ({
          title: factor.action,
          factor: factor.name,
          priority: factor.impact,
          next_step: factor.action,
        })),
      };
    }

    if (activePage === "reminders") {
      return {
        page: "reminders",
        reminders: reminders
          .filter((reminder) => reminder.status === "scheduled")
          .slice(0, 3)
          .map((reminder) => ({
            title: reminder.title,
            status: reminder.status,
            reminder_time: reminder.reminder_time,
          })),
      };
    }

    return {
      page: "unknown",
      active_page: activePage,
      ...assessmentContext,
      ...doctor,
    };
  }, [
    activePage,
    assessmentContext,
    assignedDoctor,
    assessmentHistory,
    assessmentStep,
    latestAssessmentId,
    latestPrediction,
    personalizedRiskFactors,
    questions,
    reminders,
  ]);

  const chatbotPageContext = useMemo<ChatbotPageContext>(() => ({
    ...pageChatbotContext,
    // On every page: what-if follow-ups are tied to this assessment (a retake starts them fresh).
    // What-ifs always start from the newest check-in, also while an older one is open.
    latest_assessment_id: assessmentHistory[0]?.assessment_id ?? latestAssessmentId ?? null,
  }), [pageChatbotContext, latestAssessmentId, assessmentHistory]);

  useEffect(() => {
    if (!userId) {
      setIsAssessmentHistoryLoading(false);
      return;
    }

    setIsAssessmentHistoryLoading(true);
    loadAssessmentHistory(userId)
      .then((items) => {
        setHistoryFailed(false);
        setAssessmentHistory(items);

        const latest = items[0];
        if (!latest) {
          setHasAssessment(false);
          setLatestPrediction(null);
          setLatestAssessmentId(null);
          return;
        }

        setLatestPrediction(historyItemToPrediction(latest));
        setLatestAssessmentId(latest.assessment_id);
        setHasAssessment(true);
      })
      .catch(() => {
        setHistoryFailed(true);
        setAssessmentHistory([]);
        setHasAssessment(false);
        setLatestPrediction(null);
        setLatestAssessmentId(null);
      })
      .finally(() => setIsAssessmentHistoryLoading(false));

    loadReminders(userId)
      .then(setReminders)
      .catch(() => setReminders([]));
  }, [userId, historyAttempt]);

  const refreshReminders = async () => {
    if (!userId) {
      setReminders([]);
      return;
    }
    setReminders(await loadReminders(userId));
  };

  const updateAssessment = <Key extends keyof AssessmentForm>(
    key: Key,
    value: AssessmentForm[Key],
  ) => setAssessment((current) => ({ ...current, [key]: value }));

  const startNewAssessment = async () => {
    let asked: Questions;
    try {
      asked = await loadQuestions();
    } catch (error) {
      setDeleteError(error instanceof Error ? error.message : "The assessment can't be opened right now.");
      return;
    }
    // A retake starts from the last answers, so a diagnosis or habit is not reset without the patient noticing.
    const last = assessmentHistory[0];
    setQuestions(asked);
    if (asked === TEHRAN_METHOD) setAssessment(last ? checkInFrom(last) : emptyCheckIn());
    else setAssessment(last ? historyItemToAssessmentForm(last) : createAssessmentDraft());
    setDeleteError(null);
    setAssessmentStep(0);
    setAssessmentError(null);
    setViewingAssessmentId(null);
    setActivePage("assessment");
  };

  const changePage = (tab: PatientTab) => {
    setDeleteError(null);
    if (tab !== "assessment") {
      setViewingAssessmentId(null);
      // Leaving an older check-in: the other pages (and the action plan) work from the newest one again.
      const newest = assessmentHistory[0];
      if (newest && newest.assessment_id !== latestAssessmentId) {
        setLatestPrediction(historyItemToPrediction(newest));
        setLatestAssessmentId(newest.assessment_id);
      }
    }
    setActivePage(tab);
  };

  const viewAssessmentRecord = (item: AssessmentHistoryItem) => {
    // Saved answers are shown with the questions they were given to.
    const tehran = item.prediction_method === TEHRAN_METHOD;
    setQuestions(tehran ? TEHRAN_METHOD : "fasterrisk_score_card");
    setAssessment(tehran ? checkInFrom(item) : historyItemToAssessmentForm(item));
    setAssessmentStep(0);
    setAssessmentError(null);
    setLatestPrediction(historyItemToPrediction(item));
    setLatestAssessmentId(item.assessment_id);
    setViewingAssessmentId(item.assessment_id);
    setHasAssessment(true);
    setActivePage("assessment");
  };

  const deleteAssessmentRecord = async (item: AssessmentHistoryItem) => {
    if (!userId) {
      setDeleteError("Sign in before deleting a check-in.");
      return;
    }

    setDeleteError(null);
    try {
      await deletePatientAssessment(item.assessment_id, userId);
      const items = await loadAssessmentHistory(userId);
      setAssessmentHistory(items);

      const latest = items[0];
      if (!latest) {
        setHasAssessment(false);
        setLatestPrediction(null);
        setLatestAssessmentId(null);
        return;
      }

      if (latestAssessmentId === item.assessment_id || !latestAssessmentId) {
        setLatestPrediction(historyItemToPrediction(latest));
        setLatestAssessmentId(latest.assessment_id);
      }
      setHasAssessment(true);
    } catch (error) {
      setDeleteError(error instanceof Error ? error.message : DELETE_FAILED);
    }
  };

  const completeAssessment = async () => {
    if (!userId) {
      setAssessmentError("Sign in before saving an assessment.");
      return;
    }

    setIsAssessmentLoading(true);
    setAssessmentError(null);

    try {
      const response = await sessionFetch(`${API_BASE_URL}/api/patient-assessments`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(questions === TEHRAN_METHOD ? checkInPayload(assessment, userId) : formToPatientAssessmentPayload(assessment, userId)),
      });

      if (!response.ok) {
        const detail = (await response.json().catch(() => null))?.detail;
        throw new Error(typeof detail?.message === "string" ? detail.message : "Your check-in couldn't be saved. Please check your answers and try again.");
      }

      const data = await response.json();
      setLatestPrediction(data.prediction);
      setLatestAssessmentId(data.assessment_id);
      setViewingAssessmentId(null);
      setHasAssessment(true);
      setAssessmentHistory(await loadAssessmentHistory(userId));
      setHistoryFailed(false);
      setActivePage("risk");
    } catch (error) {
      setAssessmentError(error instanceof Error ? error.message : "Unable to save this assessment.");
    } finally {
      setIsAssessmentLoading(false);
    }
  };

  /** Buttons under a chatbot reply: open booking, a new reminder, or the action plan. */
  const handleChatAction = (action: ChatAction) => {
    if (action === "book_appointment") {
      setBookingRequest({ reason: "Heart health review", suggestBefore: new Date(Date.now() + 14 * 24 * 60 * 60 * 1000) });
      changePage("appointments");
    } else if (action === "new_reminder") {
      setOpenReminderForm(true);
      changePage("reminders");
    } else if (action === "open_risk_explorer") {
      changePage("risk");
    } else {
      changePage("action");
    }
  };

  return (
    <ChatbotContextProvider>
      <ChatbotContextSync context={chatbotPageContext} />
      <main className="min-h-screen bg-[#F8FAFC] text-slate-950 lg:grid lg:grid-cols-[280px_1fr]">
        <PatientSidebar activePage={activePage} onChange={changePage} currentUser={currentUser} onLogout={onLogout} />

        <section className="min-w-0 px-5 py-5 lg:px-8">
          <div className="mx-auto w-full max-w-6xl">
            <TopBar
              onLogout={onLogout}
              userName={currentUser?.fullName || currentUser?.email || "Your account"}
              activePage={activePage}
              onChange={changePage}
            />

            {currentUser?.expertRequested && userId && <ExpertApplicationNotice key={userId} userId={userId} />}

            <div className="mt-5">
            {activePage === "assessment" ? (
              <PatientRiskAssessment
                questions={questions}
                filledIn={!viewingAssessmentId && assessmentHistory.length > 0}
                form={assessment}
                step={assessmentStep}
                setStep={setAssessmentStep}
                updateField={updateAssessment}
                prediction={latestPrediction}
                error={assessmentError}
                isLoading={isAssessmentLoading}
                readOnly={Boolean(viewingAssessmentId)}
                onComplete={completeAssessment}
                onExitReadOnly={() => {
                  setViewingAssessmentId(null);
                  setActivePage("risk");
                }}
                Notice={Notice}
                SectionTitle={SectionTitle}
              />
            ) : null}
            {activePage === "risk" && historyFailed ? (
              <Card>
                <CardHeader title="Your saved results couldn't be loaded" subtitle="They are not lost. Please try again in a few minutes." />
                <Button className="mt-4" onClick={() => setHistoryAttempt((attempt) => attempt + 1)}>
                  Try again
                </Button>
              </Card>
            ) : null}
            {activePage === "risk" && deleteError ? (
              <div role="alert">
                <Notice tone="danger">{deleteError}</Notice>
              </div>
            ) : null}
            {activePage === "risk" && !historyFailed ? (
              <AssessmentHistoryPage
                userId={userId}
                items={assessmentHistory}
                selectedAssessmentId={latestAssessmentId}
                hasAssessment={hasAssessment}
                isAssessmentHistoryLoading={isAssessmentHistoryLoading}
                riskFactors={personalizedRiskFactors}
                onStartAssessment={startNewAssessment}
                onViewAssessment={viewAssessmentRecord}
                onDeleteAssessment={deleteAssessmentRecord}
              />
            ) : null}
            {activePage === "action" ? (
              <ActionPlanPage
                userId={userId}
                assessmentId={latestAssessmentId ?? assessmentHistory[0]?.assessment_id ?? null}
                guidanceAssessment={assessmentHistory.find((item) => item.assessment_id === latestAssessmentId) ?? assessmentHistory[0] ?? null}
                reminders={reminders}
                onRemindersChanged={refreshReminders}
                onBookAppointment={(request) => {
                  setBookingRequest(request);
                  changePage("appointments");
                }}
                onDoctorChosen={setAssignedDoctor}
              />
            ) : null}
            {activePage === "reminders" ? (
              <RemindersPage
                userId={userId}
                reminders={reminders}
                onRefresh={refreshReminders}
                onOpenAppointments={() => changePage("appointments")}
                startCreate={openReminderForm}
                onCreateStarted={() => setOpenReminderForm(false)}
              />
            ) : null}
            {activePage === "appointments" ? (
              <AppointmentsPage
                userId={userId}
                assessments={assessmentHistory}
                onRemindersChanged={refreshReminders}
                bookingRequest={bookingRequest}
                onBookingRequestHandled={() => setBookingRequest(null)}
                onDoctorChosen={setAssignedDoctor}
              />
            ) : null}
            {activePage === "navigator" ? <CareNavigator /> : null}
            </div>

            {/* The sidebar (and its safety note) is hidden below lg, so the note sits under the page there. */}
            <p className="mt-8 rounded-2xl border border-cyan-100 bg-cyan-50 px-4 py-3 text-sm leading-6 text-cyan-900 lg:hidden">
              <strong className="font-semibold">Safety note:</strong> This platform supports health awareness and does not replace medical advice.
            </p>
          </div>
        </section>
      </main>
      <VirtualCareChatbot userId={userId} onAction={handleChatAction} />
      <ReminderNotifier
        userId={userId}
        reminders={reminders}
        onRefresh={refreshReminders}
        onOpenReminders={() => changePage("reminders")}
      />
    </ChatbotContextProvider>
  );
}

function ChatbotContextSync({ context }: { context: ChatbotPageContext }) {
  const { setChatbotContext } = useChatbotContext();

  useEffect(() => {
    setChatbotContext(context);
  }, [context, setChatbotContext]);

  return null;
}

function PatientSidebar({
  activePage,
  onChange,
  currentUser,
  onLogout,
}: {
  activePage: PatientTab;
  onChange: (tab: PatientTab) => void;
  currentUser?: CurrentUser | null;
  onLogout?: () => void;
}) {
  const displayName = currentUser?.fullName || currentUser?.email || "Your account";
  return (
    <aside className="z-20 hidden flex-col gap-5 overflow-y-auto border-r border-slate-200 bg-white px-4 py-5 text-slate-950 lg:sticky lg:top-0 lg:flex lg:h-screen">
      <div className="rounded-[22px] bg-slate-950 p-5 text-white">
        <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-cyan-400/20 text-cyan-200">
          <Activity className="h-6 w-6" />
        </div>
        <h1 className="mt-4 text-xl font-bold">CardioXAI</h1>
        <p className="mt-1 text-sm text-slate-300">General User Workspace</p>
      </div>

      <nav className="grid gap-2 md:grid-cols-2 lg:grid-cols-1">
        {navItems.map((item) => {
          const Icon = item.icon;
          const selected = activePage === item.id;

          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onChange(item.id)}
              className={`flex w-full items-center gap-3 rounded-2xl px-4 py-3 text-left text-sm font-semibold transition ${
                selected
                  ? "bg-cyan-50 text-cyan-700 ring-1 ring-cyan-100"
                  : "text-slate-600 hover:bg-slate-100 hover:text-slate-950"
              }`}
            >
              <Icon className="h-5 w-5 shrink-0" />
              {item.label}
            </button>
          );
        })}
      </nav>

      <div className="mt-auto rounded-[22px] border border-cyan-100 bg-cyan-50 p-5 text-sm">
        <strong className="block text-cyan-950">Safety note</strong>
        <span className="mt-2 block leading-6 text-cyan-800">
          This platform supports health awareness and does not replace medical advice.
        </span>
      </div>

      {/* Account and Log out: same card as the clinician sidebar (domain-expert/components/Layout.tsx). */}
      <div className="rounded-2xl border border-slate-200 p-4">
        <p className="truncate text-sm font-bold text-slate-900" title={displayName}>{displayName}</p>
        {currentUser?.email && currentUser.fullName ? <p className="truncate text-xs text-slate-500">{currentUser.email}</p> : null}
        {onLogout ? (
          <Button variant="secondary" className="mt-3 w-full" onClick={onLogout}>
            <LogOut aria-hidden="true" className="h-4 w-4" />
            Log out
          </Button>
        ) : null}
      </div>
    </aside>
  );
}

/**
 * Header: product name. Below the lg breakpoint (where the sidebar and its account card are hidden) it also
 * carries the signed-in user, Log out and the page tabs, so they are always one tap away.
 */
function TopBar({
  onLogout,
  userName,
  activePage,
  onChange,
}: {
  onLogout?: () => void;
  userName: string;
  activePage: PatientTab;
  onChange: (tab: PatientTab) => void;
}) {
  return (
    <header className="border-b border-slate-200">
      <div className="flex flex-col gap-2 pb-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="flex items-center gap-2 text-sm font-semibold tracking-tight text-cyan-800">
          <HeartPulse aria-hidden="true" className="h-4 w-4 shrink-0" />
          Personalized cardiovascular disease monitoring
        </p>

        <div className="flex flex-wrap items-center gap-2 lg:hidden">
          <div className="max-w-[14rem] truncate rounded-2xl border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-slate-800" title={userName}>
            {userName}
          </div>
          {onLogout ? (
            <Button variant="secondary" onClick={onLogout}>
              <LogOut aria-hidden="true" className="h-4 w-4" />
              Log out
            </Button>
          ) : null}
        </div>
      </div>

      <nav aria-label="Patient pages" className="-mx-1 lg:hidden">
        <ul className="flex gap-1 overflow-x-auto py-1.5 [scrollbar-width:none]">
          {navItems.map((item) => {
            const Icon = item.icon;
            const selected = activePage === item.id;
            return (
              <li key={item.id} className="shrink-0">
                <button
                  type="button"
                  aria-current={selected ? "page" : undefined}
                  onClick={() => onChange(item.id)}
                  className={`flex min-h-10 items-center gap-2 rounded-xl px-3 text-sm font-semibold transition focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 ${
                    selected ? "bg-cyan-50 text-cyan-800 ring-1 ring-cyan-200" : "text-slate-600 hover:bg-slate-100 hover:text-slate-950"
                  }`}
                >
                  <Icon aria-hidden="true" className="h-4 w-4 shrink-0" />
                  {item.label}
                </button>
              </li>
            );
          })}
        </ul>
      </nav>
    </header>
  );
}

function CareNavigator() {
  return (
    <section className="grid gap-6">
      <SectionTitle
        label="Virtual care navigator"
        title="Ask simple health questions"
        description="A conversational assistant can provide education and guide users on when to consult a physician."
      />

      <div className="grid gap-6 xl:grid-cols-[1.5fr_0.8fr]">
        <Card className="grid gap-4 p-6">
          <ChatMessage sender="Care Navigator" type="bot">
            Hello! I can help explain your CVD risk result in simple language. What would you like to understand?
          </ChatMessage>

          <div className="flex flex-wrap gap-3">
            <SuggestionButton>What does moderate risk mean?</SuggestionButton>
            <SuggestionButton>Why is blood pressure important?</SuggestionButton>
            <SuggestionButton>When should I consult a doctor?</SuggestionButton>
          </div>

          <ChatMessage type="user">How can I lower my risk safely?</ChatMessage>
          <ChatMessage sender="Care Navigator" type="bot">
            Start with realistic changes, such as regular walking, lower salt intake, and consistent monitoring. For personal medical advice, consult a healthcare professional.
          </ChatMessage>

          <div className="mt-2 grid gap-3 sm:grid-cols-[1fr_auto]">
            <input className="form-input" placeholder="Type your question here..." />
            <Button>
              Send
              <ArrowRight className="h-4 w-4" />
            </Button>
          </div>
        </Card>

        <Card className="p-6">
          <CardHeader title="When to seek help" />
          <p className="mt-4 leading-7 text-slate-600">Consider consulting a healthcare professional if:</p>
          <ul className="mt-3 list-disc space-y-2 pl-5 leading-7 text-slate-600">
            <li>Your risk category is high.</li>
            <li>You are unsure how to interpret your result.</li>
            <li>You experience chest pain, shortness of breath, or severe symptoms.</li>
          </ul>
          <Notice tone="soft">This navigator provides general education only.</Notice>
        </Card>
      </div>
    </section>
  );
}

function Notice({
  tone,
  children,
}: {
  tone: "soft" | "warning" | "danger";
  children: React.ReactNode;
}) {
  const toneClass = {
    soft: "border-cyan-100 bg-cyan-50 text-cyan-800",
    warning: "border-amber-100 bg-amber-50 text-amber-800",
    danger: "border-red-100 bg-red-50 text-red-700",
  }[tone];

  return <div className={`mt-4 rounded-2xl border p-4 text-sm leading-6 ${toneClass}`}>{children}</div>;
}

function SectionTitle({
  label,
  title,
  description,
}: {
  label: string;
  title: string;
  description: string;
}) {
  return (
    <div className="max-w-3xl">
      <p className="text-sm font-semibold text-cyan-700">{label}</p>
      <h2 className="mt-2 text-3xl font-bold tracking-tight text-slate-950 md:text-4xl">
        {title}
      </h2>
      <p className="mt-4 text-base leading-7 text-slate-600">{description}</p>
    </div>
  );
}

function ChatMessage({
  sender,
  type,
  children,
}: {
  sender?: string;
  type: "bot" | "user";
  children: React.ReactNode;
}) {
  const isUser = type === "user";

  return (
    <div className={`max-w-[85%] rounded-[22px] p-4 leading-7 ${isUser ? "justify-self-end bg-cyan-50" : "bg-slate-100"}`}>
      {sender ? <strong className="block text-slate-900">{sender}</strong> : null}
      <p className="mt-1 text-slate-600">{children}</p>
    </div>
  );
}

function SuggestionButton({ children }: { children: React.ReactNode }) {
  return (
    <button className="rounded-full border border-slate-200 bg-white px-4 py-2 text-sm font-bold text-cyan-700 transition hover:border-cyan-300 hover:bg-cyan-50">
      {children}
    </button>
  );
}

const RETIRED_SIMULATOR_PREFIX = "cardioxai.simulator.scenarios.v1:";
const RETIRED_SIMULATOR_CLEARED = "cardioxai.simulator.cleared";

/** Removes scenarios saved by the retired What-If Simulator page (browser storage only), once per browser. */
function clearRetiredSimulatorScenarios() {
  try {
    if (window.localStorage.getItem(RETIRED_SIMULATOR_CLEARED)) return;
    for (let index = window.localStorage.length - 1; index >= 0; index -= 1) {
      const key = window.localStorage.key(index);
      if (key?.startsWith(RETIRED_SIMULATOR_PREFIX)) window.localStorage.removeItem(key);
    }
    window.localStorage.setItem(RETIRED_SIMULATOR_CLEARED, "1");
  } catch {
    // Storage unavailable: nothing to clear.
  }
}
