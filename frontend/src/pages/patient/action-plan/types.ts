import type { AssessmentHistoryItem } from "../assessment-history/AssessmentHistoryPage";
import type { LucideIcon } from "lucide-react";
import type { ReminderRecord } from "../reminders/reminderApi";

export type ActionPlanPageProps = {
  userId?: string;
  assessmentId?: string | null;
  /** The user's reminders, to show which actions already have one. */
  reminders?: ReminderRecord[];
  onRemindersChanged?: () => void;
  /** Opens appointment booking, pre-filled with why the visit is needed and a suggested latest date. */
  onBookAppointment?: (request: { reason: string; suggestBefore: Date }) => void;
  /** Called with the doctor's name when a first review request makes the chosen clinician the patient's doctor. */
  onDoctorChosen?: (name: string) => void;
  /** Latest assessment: its heart history is not asked again, and it marks which "How to reach your targets" topics apply. */
  guidanceAssessment?: AssessmentHistoryItem | null;
};

/** A factor the model's SHAP explanation says raises this user's estimate (rank 1 = strongest). */
export type RiskDriver = {
  rank: number;
  label: string;
  importance_percentage?: number | null;
};

export type Pillar = "exercise" | "diet" | "habits";

export type Weekday = "monday" | "tuesday" | "wednesday" | "thursday" | "friday" | "saturday" | "sunday";

/** An action's goal: what to do, how often, and on which days (none for a one-off task). */
export type Goal = {
  target: string;
  sessionsPerWeek: number;
  suggestedDays: Weekday[];
};

/** When to run a new risk assessment (interval by risk tier, server-api rules file). */
export type Reassessment = {
  riskCategory: string;
  intervalMonths: number;
  /** "yyyy-MM-dd" */
  dueDate: string;
};

export type PlanItem = {
  id: string;
  factorKey: string;
  pillar: Pillar;
  driver?: RiskDriver | null;
  /** Null for plans saved before goals were stored. */
  goal: Goal | null;
  /** Barriers from the questionnaire this action's barrier plan addresses. */
  helpsWith: ActionPlanBarrier[];
  /** Other risk factors this action also addresses (factor keys), when one action covers several. */
  alsoCovers?: string[];
  /** Set on fixed, hand-written actions (e.g. "medicine_adherence"); these can't be swapped. */
  templateId?: string | null;
  title: string;
  priority: "High Priority" | "Medium Priority" | "Supportive";
  factor: string;
  timeframe: string;
  reason: string;
  nextStep: string;
  barrier: string;
  measure: string;
  specificExamples?: string[];
  status?: string;
  guidelineSources?: GuidelineSource[];
  /** Who wrote it: the AI, a vetted template, or the patient's doctor. */
  source: "ai" | "template" | "doctor";
  /** Set by the doctor: the patient can't swap or remove it. */
  locked: boolean;
};

/** Where the plan is in the doctor's review (server-api action_plan_service._review_state). */
export type PlanReview = {
  status: "not_reviewed" | "reviewed" | "reviewed_with_changes" | "please_book_visit";
  modifiedSinceReview: boolean;
  requestedAt: string | null;
  flags: string[];
  reviewedAt: string | null;
  reviewedBy: string | null;
  noteToPatient: string | null;
  /** The doctor's standing note, as it was when this plan was generated. */
  doctorNote: string | null;
  /** An acute safety rule set the doctor's exercise clearance aside on this plan. */
  clearanceSuspended: boolean;
};

export type GuidelineSource = {
  source_name: string;
  page?: number | null;
  section?: string | null;
};

export type GeneratedActionPlan = {
  action_plan_id: string;
  title: string;
  summary: string;
  generated_by: "ai_assisted" | "rule_based";
  ai_model?: string | null;
  preferences?: ActionPlanPreferences | null;
  createdAt: string;
  /** The user's barriers suggest reminders ("I forget"): offer them after generating, never set them without a yes. */
  remindersByDefault: boolean;
  reassessment: Reassessment | null;
  quality?: PlanQuality | null;
  constraints?: PlanConstraints | null;
  /** Missing from servers older than stage 5. */
  review: PlanReview | null;
  items: PlanItem[];
};

/** Limits set by rules before the AI ran (server-api config/action_plan_rules.yaml). */
export type PlanConstraints = {
  exercise: {
    max_sessions_per_week: number;
    max_minutes_per_session: number;
    intensity: "light" | "light_to_moderate" | "moderate";
    intensity_description: string;
    restricted: boolean;
    /** False: no exercise actions (very high blood pressure). Missing on older plans (treat as true). */
    allowed?: boolean;
    restricted_reason?: "high_estimated_risk" | "warning_sign" | "screening_answer" | "very_high_blood_pressure" | "doctor_instruction" | null;
    /** Screening questions answered "yes" that the doctor has not acknowledged. */
    screening_flags?: ScreeningKey[];
  };
  /** Plain-language reasons shown under "Why these limits?" (includes the doctor's lines). */
  why: string[];
  /** The doctor's standing instructions as applied to this plan (missing on plans made without any). */
  doctor?: {
    exercise_clearance?: "moderate" | "light" | "none" | null;
    clearance_suspended?: boolean;
    clinical_diet_tags?: string[];
    follow_up_timing?: string | null;
    max_minutes?: number | null;
    max_sessions?: number | null;
    /** The lines of `why` that come from the doctor (missing on plans made before this field). */
    why?: string[];
  } | null;
};

/** How the plan was checked: AI items by server-side rules, or hand-vetted templates. */
export type PlanQuality = {
  checked: boolean;
  method: "rule_checks" | "vetted_templates";
  auto_fixed: number;
  replaced: { title: string; issues: string[]; with: "rewritten" | "template" }[];
};

export type ActionPlanBarrier = "busy" | "low_energy" | "cost" | "forgetful" | "motivation";
export type ActionPlanDiet = "halal" | "vegetarian";

export type ScreeningKey =
  | "chest_pain"
  | "fainting"
  | "breathlessness"
  | "palpitations"
  | "heart_disease_or_stroke"
  | "advised_no_exercise";

/** Pre-exercise safety answers (true = yes). */
export type Screening = Record<ScreeningKey, boolean>;

/** Answers from the questionnaire shown before generating; sent to server-api as-is. */
export type ActionPlanPreferences = {
  time_per_day: "5-10" | "15-20" | "30+";
  /** At least one. */
  main_barriers: ActionPlanBarrier[];
  readiness: "start_small" | "somewhat_ready" | "very_ready";
  /** Empty means no dietary preference. */
  diets: ActionPlanDiet[];
  /** Missing on plans saved before the safety questions. */
  screening?: Screening | null;
  /** Optional: takes medicine a doctor prescribed for BP, cholesterol or diabetes (shows a fixed reminder). */
  takes_prescribed_medicine?: boolean | null;
};

export type PlanIcon = LucideIcon;
