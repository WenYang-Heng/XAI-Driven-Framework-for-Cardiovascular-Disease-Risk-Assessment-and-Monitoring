/** Malaysian labs usually report cholesterol and glucose in mmol/L; the model was trained on mg/dL. */
export type LabUnit = "mg/dL" | "mmol/L";

export const MMOL_TO_MGDL = { tot_chol: 38.67, glucose: 18.016 } as const;
export type LabKey = keyof typeof MMOL_TO_MGDL;

export const isLabKey = (key: string): key is LabKey => key in MMOL_TO_MGDL;

/** Convert what the clinician typed into the mg/dL value the model expects. */
export function toMgdl(key: string, typed: string, unit: LabUnit): number {
  const value = Number(typed);
  return unit === "mmol/L" && isLabKey(key) ? Math.round(value * MMOL_TO_MGDL[key] * 10) / 10 : value;
}

/** Show a stored mg/dL value in the unit the clinician picked. */
export function fromMgdl(key: string, value: number, unit: LabUnit): number {
  return unit === "mmol/L" && isLabKey(key) ? Math.round((value / MMOL_TO_MGDL[key]) * 10) / 10 : value;
}
