import type { LucideIcon } from "lucide-react";
import type { ReminderRecord } from "../reminders/reminderApi";

export type RiskCategory = {
  label: string;
  tone: "green" | "amber" | "red";
};

export type RiskFactor = {
  name: string;
  type: "Modifiable" | "Non-modifiable";
  impact: string;
  description: string;
  action: string;
};

export type ActionPlanPageProps = {
  currentCategory: RiskCategory;
  riskFactors: RiskFactor[];
  userId?: string;
  assessmentId?: string | null;
  /** The user's reminders, to show which actions already have one. */
  reminders?: ReminderRecord[];
  onRemindersChanged?: () => void;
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
  /** The user's barriers turn reminders on by default ("I forget"): set one per action after generating. */
  remindersByDefault: boolean;
  reassessment: Reassessment | null;
  quality?: PlanQuality | null;
  constraints?: PlanConstraints | null;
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
    restricted_reason?: "high_estimated_risk" | "screening_answer" | "very_high_blood_pressure" | null;
    /** Screening questions answered "yes". */
    screening_flags?: ScreeningKey[];
  };
  /** Plain-language reasons shown under "Why these limits?". */
  why: string[];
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
  /** Optional: takes medicine a doctor prescribed for BP, cholesterol or diabetes (adds a fixed habit). */
  takes_prescribed_medicine?: boolean | null;
};

export type PlanIcon = LucideIcon;
