import { ArrowRight } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { Card } from "../../../components/ui/Card";
import { BestAchievableCard } from "../risk-explorer/BestAchievableCard";
import { EstimateCard } from "../risk-explorer/EstimateCard";
import { ReasonsCard } from "../risk-explorer/ReasonsCard";
import { RiskScoreCard } from "../risk-explorer/RiskScoreCard";
import { ScoreCardFactors } from "../risk-explorer/ScoreCardFactors";
import { TryChangesCard } from "../risk-explorer/TryChangesCard";
import { TopRiskFactors } from "../risk-explorer/TopRiskFactors";
import { isScoreCardMethod, scoreCardOf, type ScoreCardExplanation } from "../risk-explorer/scoreCard";
import { tehranOf, type TehranExplanation } from "../risk-explorer/tehranResult";
import type { RiskFactor } from "../risk-explorer/types";
import { CheckInHistory } from "./CheckInHistory";

export type AssessmentHistoryItem = {
  assessment_id: string;
  created_at?: string;
  assessed_at?: string;
  /** Null when no percentage applies; the category is null too when there is not enough data for one. */
  risk_score: number | null;
  risk_category: "low" | "moderate" | "high" | null;
  confidence_level: "low" | "medium" | "high" | null;
  prediction_method?: string;
  /** Which score card scored it (null when not a score card); only results with the same version are compared. */
  score_card_version?: string | null;
  age?: number | null;
  sex?: number | string | null;
  height_cm?: number | null;
  weight?: number | null;
  estimated_inputs?: {
    systolic_bp?: number | null;
    total_cholesterol?: number | null;
  };
  missing_inputs?: string[];
  bp_input_type?: string;
  systolic_bp?: number | null;
  diastolic_bp?: number | null;
  bp_category?: string | null;
  cholesterol_input_type?: string;
  total_cholesterol?: number | null;
  cholesterol_category?: string | null;
  /** mg/dL, like total_cholesterol. Only on check-ins for the Tehran model, like the three answers below. */
  hdl_cholesterol?: number | null;
  fasting_glucose?: number | null;
  bp_medication?: string | null;
  earlier_heart_disease?: string | null;
  earlier_stroke?: string | null;
  glucose_category?: string | null;
  diabetes_history?: string | null;
  smoking_status?: string | null;
  cigarettes_per_day?: "under_10" | "10_or_more" | null;
  diagnosed_hypertension?: "yes" | "no" | "unsure" | null;
  activity_level?: string | null;
  alcohol_intake?: string | null;
  weight_category?: string | null;
  explanation?: PatientExplanation;
};

export type PatientExplanation =
  | string[]
  | {
      summary?: string[];
      xai?: {
        method?: string;
        top_factors?: XaiTopFactor[];
        supporting_method?: string;
        lime_top_factors?: XaiTopFactor[];
        consistency_note?: string;
        fallback_reason?: string;
        lime_fallback_reason?: string;
      };
      /** Present when scored by the FasterRisk score (see risk-explorer/scoreCard.ts). */
      score_card?: ScoreCardExplanation;
      /** Present when scored by the Tehran model. */
      risk_model?: TehranExplanation;
      disclaimer?: string;
    };

export type XaiTopFactor = {
  feature: string;
  user_friendly_label: string;
  direction: "increased_risk" | "decreased_risk";
  importance: number;
  importance_percentage?: number;
  plain_language: string;
  input_value: number;
  modifiable?: boolean;
};

type AssessmentHistoryPageProps = {
  /** Signed-in user, for the best achievable estimate (simulator endpoint). */
  userId?: string;
  items: AssessmentHistoryItem[];
  selectedAssessmentId?: string | null;
  hasAssessment: boolean;
  isAssessmentHistoryLoading?: boolean;
  /** Factors for results from the older models (score-card results explain themselves). */
  riskFactors: RiskFactor[];
  onStartAssessment: () => void;
  onViewAssessment: (item: AssessmentHistoryItem) => void;
  onDeleteAssessment: (item: AssessmentHistoryItem) => void;
};

export function AssessmentHistoryPage({
  userId,
  items,
  selectedAssessmentId,
  hasAssessment,
  isAssessmentHistoryLoading = false,
  riskFactors,
  onStartAssessment,
  onViewAssessment,
  onDeleteAssessment,
}: AssessmentHistoryPageProps) {
  const current = items.find((item) => item.assessment_id === selectedAssessmentId) ?? items[0];
  const scoreCard = current && isScoreCardMethod(current.prediction_method) ? scoreCardOf(current.explanation) : null;
  const tehran = current ? tehranOf(current.explanation) : null;

  if (isAssessmentHistoryLoading) {
    return (
      <section className="grid gap-6">
        <h2 className="text-3xl font-bold tracking-tight text-slate-950 md:text-4xl">Risk Explorer</h2>
        <Card className="p-6">
          <div className="grid gap-4 md:grid-cols-[1fr_auto] md:items-center">
            <div>
              <h3 className="text-xl font-bold tracking-tight text-slate-950">Loading your latest assessment</h3>
              <p className="mt-3 leading-7 text-slate-600">Checking your saved assessment history before showing your result.</p>
            </div>
            <div className="h-10 w-10 animate-spin rounded-full border-4 border-cyan-100 border-t-cyan-600" />
          </div>
        </Card>
      </section>
    );
  }

  return (
    <section className="grid gap-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <h2 className="text-3xl font-bold tracking-tight text-slate-950 md:text-4xl">Risk Explorer</h2>
        {hasAssessment && items.length > 0 ? (
          <Button onClick={onStartAssessment}>
            Retake assessment
            <ArrowRight className="h-4 w-4" />
          </Button>
        ) : null}
      </div>

      {!hasAssessment || !current ? (
        <Card className="p-6">
          <div className="grid gap-4 md:grid-cols-[1fr_auto] md:items-center">
            <div>
              <h3 className="text-xl font-bold tracking-tight text-slate-950">No saved assessments yet</h3>
              <p className="mt-2 leading-7 text-slate-600">Complete the guided assessment to save your first result.</p>
            </div>
            <Button onClick={onStartAssessment}>
              Start assessment
              <ArrowRight className="h-4 w-4" />
            </Button>
          </div>
        </Card>
      ) : (
        <>
          <div className="grid gap-6 xl:grid-cols-[0.95fr_1.05fr]">
            {tehran ? <EstimateCard item={current} model={tehran} /> : null}
            {tehran ? <ReasonsCard item={current} model={tehran} /> : null}
            {tehran ? null : <RiskScoreCard
              risk={Number(current.risk_score ?? 0)}
              level={current.risk_category ?? "low"}
              isScoreCard={Boolean(scoreCard)}
              outcome={scoreCard?.outcome}
              cardVersion={scoreCard?.card_version}
              lastAssessedAt={current.assessed_at ?? current.created_at}
            />}
            {tehran ? null : scoreCard ? (
              <ScoreCardFactors card={scoreCard} risk={Number(current.risk_score ?? 0)} />
            ) : (
              <TopRiskFactors factors={riskFactors} />
            )}
          </div>

          {tehran?.score_applies ? <TryChangesCard item={current} /> : null}
          {/* Best achievable is only for results on the current 8-rule card (older cards have no simulator). */}
          {scoreCard?.card_version && userId ? <BestAchievableCard assessment={current} userId={userId} /> : null}

          <CheckInHistory items={items} onView={onViewAssessment} onDelete={onDeleteAssessment} />
        </>
      )}
    </section>
  );
}
