/**
 * Cholesterol and glucose are typed and shown in mmol/L, the unit Malaysian labs report. Saved values, the API and the
 * models stay in mg/dL, the unit the models were trained on, so the unit on screen changes no risk result.
 * Server copy: server-api/app/services/lab_units.py.
 */
export const LAB_UNIT = "mmol/L";
const MGDL_PER_MMOL = { tot_chol: 38.67, hdl: 38.67, glucose: 18.016 } as const;
export type LabKey = keyof typeof MGDL_PER_MMOL;

export const isLabKey = (key: string): key is LabKey => key in MGDL_PER_MMOL;

/** A typed lab value in the mg/dL the model expects. Other readings pass through unchanged. */
export function toMgdl(key: string, typed: string): number {
  const value = Number(typed);
  return isLabKey(key) ? Math.round(value * MGDL_PER_MMOL[key] * 10) / 10 : value;
}

/** A saved mg/dL value in mmol/L, to one decimal as labs print it. Other readings pass through unchanged. */
export function toMmol(key: string, mgdl: number): number {
  return isLabKey(key) ? Math.round((mgdl / MGDL_PER_MMOL[key]) * 10) / 10 : mgdl;
}

/** The lowest and highest value a form may ask for: rounded inwards, so both are accepted. */
export function typedLimits(key: string, [low, high]: readonly [number, number]): [number, number] {
  if (!isLabKey(key)) return [low, high];
  return [Math.ceil((low / MGDL_PER_MMOL[key]) * 10) / 10, Math.floor((high / MGDL_PER_MMOL[key]) * 10) / 10];
}

/** 240 -> "6.2 mmol/L". */
export const cholesterolText = (mgdl: number) => `${toMmol("tot_chol", mgdl).toFixed(1)} ${LAB_UNIT}`;
