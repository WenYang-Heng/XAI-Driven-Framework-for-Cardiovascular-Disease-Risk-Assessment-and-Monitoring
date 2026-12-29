/** What server-api `patient_risk.py` explains about a check-in scored by the Tehran model. */
export type TehranAlert = { code: string; severity: "urgent" | "warning" | "info"; title: string; message: string };

export type TehranFactor = {
  key: string;
  label: string;
  /** The patient's own value, in words. */
  reading: string;
  /** Raises the estimate above that of a typical person of the same age and sex. */
  applies: boolean;
  /** Internal ordering only; never shown. */
  weight: number;
  note: string | null;
};

export type TehranExplanation = {
  model_name: string;
  /** Null without a percentage, because no model was asked. */
  model_version?: string | null;
  outcome: string;
  /** False when there is no percentage: earlier heart disease or stroke, or under 30. */
  score_applies: boolean;
  typical_risk: number | null;
  factors: TehranFactor[];
  alerts: TehranAlert[];
};

export function tehranOf(explanation: unknown): TehranExplanation | null {
  if (!explanation || typeof explanation !== "object" || Array.isArray(explanation)) return null;
  const model = (explanation as { risk_model?: TehranExplanation }).risk_model;
  return model && Array.isArray(model.factors) && Array.isArray(model.alerts) ? model : null;
}
