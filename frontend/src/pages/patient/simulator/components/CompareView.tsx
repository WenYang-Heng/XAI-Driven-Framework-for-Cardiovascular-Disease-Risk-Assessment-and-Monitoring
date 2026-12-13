import { useEffect, useState } from "react";
import { ArrowRight, Bookmark, History, Loader2, Trash2, Upload } from "lucide-react";
import { Badge } from "../../../../components/ui/Badge";
import { Button } from "../../../../components/ui/Button";
import { Card } from "../../../../components/ui/Card";
import type { SavedScenario } from "../savedScenarios";
import { normaliseInputs, simulateScenario, type FixedInputs, type ScenarioInputs, type SimulationResult } from "../simulatorApi";
import { RiskPill, formatPercent } from "./RiskHero";
import { RiskBand, thresholdsOf } from "./RiskVisuals";
import { WarningItem } from "./SafetyPanel";

type Scored = { status: "loading" } | { status: "done"; result: SimulationResult } | { status: "error" };

/**
 * Saved scenarios side by side. Each is re-scored against the latest assessment, so a scenario
 * saved before a retake still compares like-for-like with the patient's current values.
 */
export function CompareView({
  scenarios,
  fixed,
  baseline,
  currentAssessmentId,
  onLoad,
  onDelete,
  onGoExplore,
}: {
  scenarios: SavedScenario[];
  fixed: FixedInputs;
  baseline: ScenarioInputs;
  currentAssessmentId: string;
  onLoad: (scenario: SavedScenario) => void;
  onDelete: (id: string) => void;
  onGoExplore: () => void;
}) {
  const [scored, setScored] = useState<Record<string, Scored>>({});

  useEffect(() => {
    const controller = new AbortController();
    setScored(Object.fromEntries(scenarios.map((scenario) => [scenario.id, { status: "loading" } as Scored])));
    for (const scenario of scenarios) {
      simulateScenario(fixed, baseline, normaliseInputs(scenario.inputs, baseline), controller.signal)
        .then((result) => setScored((current) => ({ ...current, [scenario.id]: { status: "done", result } })))
        .catch(() => {
          if (!controller.signal.aborted) setScored((current) => ({ ...current, [scenario.id]: { status: "error" } }));
        });
    }
    return () => controller.abort();
  }, [scenarios, fixed, baseline]);

  if (!scenarios.length) {
    return (
      <Card className="grid justify-items-start gap-3 p-6">
        <span className="grid h-12 w-12 place-items-center rounded-2xl bg-cyan-50 text-cyan-700">
          <Bookmark aria-hidden="true" className="h-6 w-6" />
        </span>
        <h3 className="text-lg font-bold tracking-tight text-slate-950">No saved scenarios yet</h3>
        <p className="max-w-xl leading-7 text-slate-600">
          Build a scenario in Explore and choose <strong>Save scenario</strong>. Save a few different plans, such as
          "blood pressure first" or "weight and cholesterol", to compare them here.
        </p>
        <Button onClick={onGoExplore}>
          Go to Explore
          <ArrowRight aria-hidden="true" className="h-4 w-4" />
        </Button>
      </Card>
    );
  }

  const lowestId = lowestScenarioId(scenarios, scored);

  return (
    <div className="grid gap-4">
      <p className="text-sm leading-6 text-slate-500">
        Each scenario is re-scored against your latest assessment. Saved scenarios are kept in this browser only.
      </p>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {scenarios.map((scenario) => {
          const state = scored[scenario.id] ?? { status: "loading" };
          const result = state.status === "done" ? state.result : null;
          const serious = result?.safety_warnings.filter((warning) => warning.severity !== "info") ?? [];
          const changes = result
            ? result.changes.map((change) => ({ label: change.label, from: change.from_value, to: change.to_value }))
            : scenario.snapshot.changes;
          const isStale = scenario.assessmentId !== currentAssessmentId;

          return (
            <Card key={scenario.id} className={`grid content-start gap-4 p-5 ${scenario.id === lowestId ? "ring-2 ring-emerald-300" : ""}`}>
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <h3 className="truncate font-bold tracking-tight text-slate-950">{scenario.name}</h3>
                  <p className="mt-0.5 text-xs text-slate-500">Saved {formatDate(scenario.savedAt)}</p>
                </div>
                {scenario.id === lowestId ? <Badge tone="green" className="shrink-0">Lowest estimate</Badge> : null}
              </div>

              {isStale ? (
                <p className="flex items-start gap-2 rounded-xl bg-slate-50 px-3 py-2 text-xs leading-5 text-slate-600">
                  <History aria-hidden="true" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  Saved from an older assessment. Shown against your latest values.
                </p>
              ) : null}

              {state.status === "loading" ? (
                <div className="flex h-24 items-center justify-center text-slate-400">
                  <Loader2 aria-label="Scoring scenario" className="h-5 w-5 animate-spin" />
                </div>
              ) : result ? (
                <>
                  <div className="flex items-end justify-between gap-3">
                    <div>
                      <p className="text-xs font-semibold text-slate-500">Now → with these changes</p>
                      <p className="text-2xl font-bold tracking-tight text-slate-950">
                        {formatPercent(result.baseline.risk_percentage)} <span className="text-slate-400">→</span>{" "}
                        {formatPercent(result.scenario.risk_percentage)}
                      </p>
                      <p className="text-xs text-slate-500">
                        {Math.abs(result.delta_pp) < 0.05
                          ? "No change on this score"
                          : `${Math.abs(result.delta_pp)} percentage points ${result.delta_pp < 0 ? "lower" : "higher"}`}
                      </p>
                    </div>
                    <RiskPill level={result.scenario.risk_category} />
                  </div>
                  <RiskBand current={result.baseline.risk_percentage} projected={result.scenario.risk_percentage} thresholds={thresholdsOf(result)} />
                </>
              ) : (
                <p className="rounded-xl bg-red-50 px-3 py-2 text-sm text-red-700">
                  Could not re-score this scenario. When saved it was {formatPercent(scenario.snapshot.scenarioPercentage)}.
                </p>
              )}

              <div>
                <p className="text-xs font-bold uppercase tracking-wide text-slate-500">Changes</p>
                {changes.length ? (
                  <ul className="mt-1.5 grid gap-1 text-sm text-slate-700">
                    {changes.map((change) => (
                      <li key={change.label}>
                        <span className="font-semibold">{change.label}:</span> {change.from} → {change.to}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-1.5 text-sm text-slate-500">Same as your current values.</p>
                )}
              </div>

              {serious.length ? (
                <div className="grid gap-1.5">
                  {serious.map((warning) => (
                    <WarningItem key={`${warning.code}-${warning.lever ?? "all"}`} warning={warning} compact />
                  ))}
                </div>
              ) : null}

              <div className="flex gap-2 border-t border-slate-100 pt-4">
                <Button variant="secondary" className="flex-1" onClick={() => onLoad(scenario)}>
                  <Upload aria-hidden="true" className="h-4 w-4" />
                  Load into Explore
                </Button>
                <button
                  type="button"
                  aria-label={`Delete ${scenario.name}`}
                  title="Delete scenario"
                  onClick={() => onDelete(scenario.id)}
                  className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl border border-red-100 bg-red-50 text-red-700 transition hover:bg-red-100"
                >
                  <Trash2 aria-hidden="true" className="h-4 w-4" />
                </button>
              </div>
            </Card>
          );
        })}
      </div>
    </div>
  );
}

function lowestScenarioId(scenarios: SavedScenario[], scored: Record<string, Scored>) {
  if (scenarios.length < 2) return null;
  let best: { id: string; value: number } | null = null;
  for (const scenario of scenarios) {
    const state = scored[scenario.id];
    if (state?.status !== "done") return null;
    // Never single out an unsafe scenario as the one to aim for.
    if (state.result.safety_warnings.some((warning) => warning.severity === "danger")) continue;
    const value = state.result.scenario.risk_percentage;
    if (!best || value < best.value) best = { id: scenario.id, value };
  }
  return best?.id ?? null;
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}
