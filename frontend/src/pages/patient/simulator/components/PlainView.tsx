import { ArrowRight, ChevronDown } from "lucide-react";
import { Badge } from "../../../../components/ui/Badge";
import type { Category, RiskLevel, ScenarioInputs, SimulationChange, SimulationResult, SimulationWarning } from "../simulatorApi";
import { WarningItem } from "./SafetyPanel";

const RISK_BADGE: Record<RiskLevel, { label: string; tone: "green" | "amber" | "red" }> = {
  low: { label: "Low", tone: "green" },
  moderate: { label: "Moderate", tone: "amber" },
  high: { label: "High", tone: "red" },
};

const CATEGORY_WORDS: Record<Category, string> = {
  normal: "normal",
  above_normal: "above normal",
  well_above_normal: "well above normal",
  unknown: "unknown",
};

/** Turns a model lever change into a short everyday phrase, e.g. "stop smoking". */
export function actionPhrase(lever: string, baseline: ScenarioInputs, scenario: ScenarioInputs) {
  switch (lever) {
    case "smoking":
      return scenario.smoking ? "start smoking" : "stop smoking";
    case "activity":
      return scenario.activityLevel === "low" ? "become less active" : "become regularly active";
    case "alcohol":
      return scenario.alcohol ? "start drinking alcohol" : "stop drinking alcohol";
    case "blood_pressure": {
      const lower = scenario.systolicBp + scenario.diastolicBp < baseline.systolicBp + baseline.diastolicBp;
      return `${lower ? "bring your blood pressure to" : "let your blood pressure rise to"} ${scenario.systolicBp}/${scenario.diastolicBp}`;
    }
    case "weight":
      return scenario.weightKg < baseline.weightKg ? `reach ${scenario.weightKg} kg` : `go up to ${scenario.weightKg} kg`;
    case "cholesterol":
      return `get your cholesterol to ${CATEGORY_WORDS[scenario.cholesterol]}`;
    case "glucose":
      return `get your blood sugar to ${CATEGORY_WORDS[scenario.glucose]}`;
    default:
      return lever;
  }
}

function joinPhrases(phrases: string[]) {
  if (phrases.length <= 1) return phrases[0] ?? "";
  if (phrases.length > 3) return `${phrases.slice(0, 2).join(", ")} and make ${phrases.length - 2} other changes`;
  return `${phrases.slice(0, -1).join(", ")} and ${phrases[phrases.length - 1]}`;
}

function capitalise(text: string) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** One plain-language sentence plus the before/after numbers. */
export function Headline({
  result,
  baseline,
  scenario,
  hasChanges,
}: {
  result: SimulationResult;
  baseline: ScenarioInputs;
  scenario: ScenarioInputs;
  hasChanges: boolean;
}) {
  const now = result.baseline;
  const next = result.scenario;
  const difference = Math.round((next.risk_percentage - now.risk_percentage) * 10) / 10;
  const actions = joinPhrases(result.changes.map((change) => actionPhrase(change.lever, baseline, scenario)));

  let sentence: string;
  if (!hasChanges) {
    sentence = "This is your estimated risk today. Pick a suggestion or change your numbers to see how it could change.";
  } else if (Math.abs(difference) < 0.5) {
    sentence = `If you ${actions}, your estimated risk would stay about the same.`;
  } else {
    sentence = `If you ${actions}, your estimated risk could ${difference < 0 ? "go down" : "go up"}.`;
  }

  return (
    <div className="grid gap-4">
      <p className="text-lg font-semibold leading-7 text-slate-900">{sentence}</p>
      <div className="flex flex-wrap items-center justify-center gap-3 rounded-[22px] bg-slate-50 p-4 sm:gap-5">
        <RiskFigure label="Now" percentage={now.risk_percentage} level={now.risk_category} />
        {hasChanges ? (
          <>
            <ArrowRight aria-hidden="true" className={`h-6 w-6 ${difference < 0 ? "text-emerald-600" : difference > 0 ? "text-red-500" : "text-slate-400"}`} />
            <RiskFigure label="With these changes" percentage={next.risk_percentage} level={next.risk_category} emphasised />
          </>
        ) : null}
      </div>
    </div>
  );
}

function RiskFigure({ label, percentage, level, emphasised = false }: { label: string; percentage: number; level: RiskLevel; emphasised?: boolean }) {
  return (
    <div className="grid justify-items-center gap-1 text-center">
      <span className="text-xs font-semibold text-slate-500">{label}</span>
      <span className={`font-bold tracking-tight text-slate-950 ${emphasised ? "text-4xl" : "text-3xl"}`}>{percentage}%</span>
      <Badge tone={RISK_BADGE[level].tone}>{RISK_BADGE[level].label} risk</Badge>
    </div>
  );
}

/** Changes ranked by their effect on their own, shown as dots instead of numbers. */
export function WhereToStart({
  changes,
  baseline,
  scenario,
}: {
  changes: SimulationChange[];
  baseline: ScenarioInputs;
  scenario: ScenarioInputs;
}) {
  if (!changes.length) return null;
  const helping = changes.filter((change) => change.risk_change_alone <= -0.0005);
  const raising = changes.filter((change) => change.risk_change_alone >= 0.0005);
  const neutral = changes.filter((change) => Math.abs(change.risk_change_alone) < 0.0005);
  const largest = Math.max(...helping.map((change) => Math.abs(change.risk_change_alone)), 0.0001);

  return (
    <section className="grid gap-3" aria-label="Where to start">
      <h4 className="font-bold text-slate-900">{helping.length > 1 ? "Where to start" : "What helps"}</h4>
      {helping.length ? (
        <ol className="grid gap-2">
          {helping.map((change, index) => {
            const share = Math.abs(change.risk_change_alone) / largest;
            const dots = share >= 0.66 ? 3 : share >= 0.33 ? 2 : 1;
            return (
              <li key={change.lever} className="flex items-center justify-between gap-3 rounded-2xl bg-slate-50 px-3 py-2.5">
                <span className="flex items-center gap-3 text-sm font-semibold text-slate-800">
                  {helping.length > 1 ? (
                    <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-cyan-100 text-xs font-bold text-cyan-800">{index + 1}</span>
                  ) : null}
                  {capitalise(actionPhrase(change.lever, baseline, scenario))}
                </span>
                <span className="flex shrink-0 items-center gap-2 text-xs text-slate-500">
                  <span aria-hidden="true" className="flex gap-0.5">
                    {[1, 2, 3].map((dot) => (
                      <span key={dot} className={`h-2.5 w-2.5 rounded-full ${dot <= dots ? "bg-emerald-500" : "bg-slate-200"}`} />
                    ))}
                  </span>
                  <span className="hidden sm:inline">{dots === 3 ? "Biggest effect" : dots === 2 ? "Medium effect" : "Smaller effect"}</span>
                  <span className="sr-only sm:hidden">{dots === 3 ? "Biggest effect" : dots === 2 ? "Medium effect" : "Smaller effect"}</span>
                </span>
              </li>
            );
          })}
        </ol>
      ) : null}
      {raising.length ? (
        <p className="rounded-2xl bg-red-50 px-3 py-2.5 text-sm leading-6 text-red-800">
          {joinPhrases(raising.map((change) => capitalise(actionPhrase(change.lever, baseline, scenario))))}{" "}
          would raise your estimated risk.
        </p>
      ) : null}
      {neutral.length ? (
        <p className="text-sm leading-6 text-slate-500">
          {joinPhrases(neutral.map((change) => capitalise(actionPhrase(change.lever, baseline, scenario))))}{" "}
          makes little difference to this estimate.
        </p>
      ) : null}
    </section>
  );
}

/** "N things to check": collapsed unless something is outside a safe range. */
export function ThingsToCheck({ warnings }: { warnings: SimulationWarning[] }) {
  const items = warnings.filter((warning) => warning.severity !== "info");
  if (!items.length) return null;
  const hasDanger = items.some((warning) => warning.severity === "danger");

  return (
    <details
      open={hasDanger}
      className={`group rounded-2xl border p-3 ${hasDanger ? "border-red-200 bg-red-50/60" : "border-amber-200 bg-amber-50/60"}`}
    >
      <summary className={`flex cursor-pointer list-none items-center justify-between gap-3 font-semibold ${hasDanger ? "text-red-800" : "text-amber-900"}`}>
        {items.length === 1 ? "1 thing to check" : `${items.length} things to check`}
        <ChevronDown aria-hidden="true" className="h-4 w-4 transition group-open:rotate-180" />
      </summary>
      <div className="mt-3 grid gap-2">
        {items.map((warning) => (
          <WarningItem key={`${warning.code}-${warning.lever ?? "all"}`} warning={warning} />
        ))}
      </div>
    </details>
  );
}
