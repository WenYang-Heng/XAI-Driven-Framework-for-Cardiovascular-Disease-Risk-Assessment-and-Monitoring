import type { Category, ScenarioInputs, SimulationChange } from "../simulatorApi";

const CATEGORY_WORDS: Record<Category, string> = {
  normal: "normal",
  above_normal: "above normal",
  well_above_normal: "well above normal",
  unknown: "unknown",
};

const WEIGHT_WORDS: Record<ScenarioInputs["weightCategory"], string> = {
  healthy: "a healthy weight",
  overweight: "overweight",
  obese: "obese",
  unsure: "an unknown weight",
};

/** Turns a lever change into a short everyday phrase, e.g. "stop smoking". */
export function actionPhrase(lever: string, baseline: ScenarioInputs, scenario: ScenarioInputs, usesWeightKg: boolean) {
  switch (lever) {
    case "smoking":
      return "stop smoking";
    case "blood_pressure": {
      const lower = scenario.systolicBp + scenario.diastolicBp < baseline.systolicBp + baseline.diastolicBp;
      return `${lower ? "bring your blood pressure to" : "let your blood pressure rise to"} ${scenario.systolicBp}/${scenario.diastolicBp}`;
    }
    case "weight":
      if (!usesWeightKg) return `move to ${WEIGHT_WORDS[scenario.weightCategory]}`;
      return scenario.weightKg < baseline.weightKg ? `reach ${scenario.weightKg} kg` : `go up to ${scenario.weightKg} kg`;
    case "cholesterol":
      return scenario.cholesterolMgdl !== null
        ? `get your cholesterol to ${scenario.cholesterolMgdl} mg/dL`
        : `get your cholesterol to ${CATEGORY_WORDS[scenario.cholesterol]}`;
    case "glucose":
      return `get your blood sugar to ${CATEGORY_WORDS[scenario.glucose]}`;
    default:
      return lever;
  }
}

function capitalise(text: string) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function percentagePoints(change: number) {
  const size = Math.round(Math.abs(change) * 1000) / 10;
  return `${size} percentage ${size === 1 ? "point" : "points"}`;
}

/**
 * "Where to start": the backend's ranking (most score points removed first; ties by how close the value
 * is to the cut-off, then a fixed order). Effects are absolute, in percentage points, each on its own.
 */
export function WhereToStart({
  changes,
  baseline,
  scenario,
  usesWeightKg,
}: {
  changes: SimulationChange[];
  baseline: ScenarioInputs;
  scenario: ScenarioInputs;
  usesWeightKg: boolean;
}) {
  if (!changes.length) return null;
  const ranked = [...changes].sort((a, b) => a.rank - b.rank);
  const helping = ranked.filter((change) => change.risk_change_alone <= -0.0005);
  const raising = ranked.filter((change) => change.risk_change_alone >= 0.0005);
  const neutral = ranked.filter((change) => Math.abs(change.risk_change_alone) < 0.0005);
  const phrase = (change: SimulationChange) => capitalise(actionPhrase(change.lever, baseline, scenario, usesWeightKg));

  return (
    <section className="grid gap-3" aria-label="Where to start">
      <h4 className="font-bold text-slate-900">{helping.length > 1 ? "Where to start" : "What helps"}</h4>
      {helping.length ? (
        <ol className="grid gap-2">
          {helping.map((change, index) => (
            <li key={change.lever} className="flex items-center justify-between gap-3 rounded-2xl bg-slate-50 px-3 py-2.5">
              <span className="flex items-center gap-3 text-sm font-semibold text-slate-800">
                {helping.length > 1 ? (
                  <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-cyan-100 text-xs font-bold text-cyan-800">
                    {index + 1}
                  </span>
                ) : null}
                {phrase(change)}
              </span>
              <span className="shrink-0 text-right text-xs font-semibold text-emerald-700">
                {percentagePoints(change.risk_change_alone)} lower
                <span className="block font-normal text-slate-500">on its own</span>
              </span>
            </li>
          ))}
        </ol>
      ) : null}
      {raising.length ? (
        <p className="rounded-2xl bg-red-50 px-3 py-2.5 text-sm leading-6 text-red-800">
          {raising.map(phrase).join(", ")} would raise your estimated risk.
        </p>
      ) : null}
      {neutral.length ? (
        <p className="text-sm leading-6 text-slate-500">
          {neutral.map(phrase).join(", ")} {neutral.length === 1 ? "does" : "do"} not cross this score's cut-off, so the number
          stays the same. {neutral.length === 1 ? "It" : "These"} can still lower your real-world risk.
        </p>
      ) : null}
    </section>
  );
}
