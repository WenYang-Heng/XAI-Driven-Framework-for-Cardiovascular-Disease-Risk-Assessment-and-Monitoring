import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import {
  Activity,
  Bookmark,
  Check,
  ChevronDown,
  Cigarette,
  ClipboardList,
  Droplets,
  HeartPulse,
  Loader2,
  RotateCcw,
  Scale,
  SlidersHorizontal,
  Stethoscope,
  Wine,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Badge } from "../../../components/ui/Badge";
import { Button } from "../../../components/ui/Button";
import { Card, CardHeader } from "../../../components/ui/Card";
import type { AssessmentHistoryItem } from "../assessment-history/AssessmentHistoryPage";
import { SCORE_CARD_METHOD } from "../risk-explorer/scoreCard";
import { CompareView } from "./components/CompareView";
import { Headline, ThingsToCheck, WhereToStart } from "./components/PlainView";
import { RiskBand, RiskIconArray, thresholdsOf } from "./components/RiskVisuals";
import { WarningItem } from "./components/SafetyPanel";
import { ContributionChart, PathwayChart } from "./components/SimulatorCharts";
import { MAX_SAVED_SCENARIOS, useSavedScenarios, type SavedScenario } from "./savedScenarios";
import {
  inputsFromAssessment,
  simulateScenario,
  type Category,
  type FixedInputs,
  type RiskLevel,
  type ScenarioInputs,
  type SimulationResult,
  type SimulationWarning,
} from "./simulatorApi";

export type SimulatorSummary = {
  current_risk_percentage: number;
  projected_risk_percentage: number;
  risk_change_points: number;
  current_category: RiskLevel;
  projected_category: RiskLevel;
  changes: { change: string; from: string; to: string; effect_alone_points: number }[];
  best_first_order: string[];
  safety_warnings: string[];
  prediction_source: SimulationResult["prediction_source"];
};

type SimulatorPageProps = {
  assessment: AssessmentHistoryItem | null;
  userId?: string;
  isLoading: boolean;
  onStartAssessment: () => void;
  onSummaryChange?: (summary: SimulatorSummary | null) => void;
};

type Preset = {
  id: string;
  title: string;
  desc: string;
  /** The inputs this suggestion changes, so it can be switched off again. */
  fields: (keyof ScenarioInputs)[];
  apply: (current: ScenarioInputs) => ScenarioInputs;
};

type Tab = "explore" | "compare";

const CATEGORY_LABELS: Record<Category, string> = {
  normal: "Normal",
  above_normal: "Above normal",
  well_above_normal: "Well above normal",
  unknown: "Not sure",
};

const RISK_LABELS: Record<RiskLevel, { label: string; tone: "green" | "amber" | "red" }> = {
  low: { label: "Low Risk", tone: "green" },
  moderate: { label: "Moderate Risk", tone: "amber" },
  high: { label: "High Risk", tone: "red" },
};

// Slider limits match what the risk model accepts; warnings flag unsafe values inside them.
const LIMITS = {
  systolic: { min: 80, max: 220 },
  diastolic: { min: 40, max: 130 },
  weight: { min: 30, max: 200 },
};

// Healthy ranges shown as a green band under the sliders (common adult reference values).
const HEALTHY = {
  systolic: { min: 90, max: 120 },
  diastolic: { min: 60, max: 80 },
};

const DEBOUNCE_MS = 350;

export function SimulatorPage({ assessment, userId, isLoading, onStartAssessment, onSummaryChange }: SimulatorPageProps) {
  useEffect(() => {
    if (!assessment || !userId) onSummaryChange?.(null);
  }, [assessment, userId, onSummaryChange]);

  if (isLoading) {
    return (
      <Card className="flex items-center gap-3 p-6 text-slate-600">
        <Loader2 className="h-5 w-5 animate-spin text-cyan-700" />
        Loading your latest assessment...
      </Card>
    );
  }

  if (!assessment || !userId) {
    return (
      <section className="grid gap-6">
        <PageIntro />
        <Card className="grid justify-items-start gap-4 p-6">
          <span className="grid h-12 w-12 place-items-center rounded-2xl bg-cyan-50 text-cyan-700">
            <ClipboardList className="h-6 w-6" />
          </span>
          <div>
            <h3 className="text-lg font-bold tracking-tight text-slate-950">Complete a risk assessment first</h3>
            <p className="mt-2 max-w-xl leading-7 text-slate-600">
              The simulator starts from your own saved health information, then lets you explore how changing
              blood pressure, weight, smoking, activity and other factors may affect your estimated risk.
            </p>
          </div>
          <Button onClick={onStartAssessment}>Start assessment</Button>
        </Card>
      </section>
    );
  }

  // Keyed so the scenario resets whenever a different assessment becomes the baseline.
  return (
    <Simulator
      key={assessment.assessment_id}
      assessment={assessment}
      userId={userId}
      onSummaryChange={onSummaryChange}
    />
  );
}

function Simulator({
  assessment,
  userId,
  onSummaryChange,
}: {
  assessment: AssessmentHistoryItem;
  userId: string;
  onSummaryChange?: (summary: SimulatorSummary | null) => void;
}) {
  const { fixed, inputs: baseline, hasWeight } = useMemo(
    () => inputsFromAssessment(assessment, userId),
    [assessment, userId],
  );
  const [tab, setTab] = useState<Tab>("explore");
  const [scenario, setScenario] = useState<ScenarioInputs>(baseline);
  const [result, setResult] = useState<SimulationResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isScoring, setIsScoring] = useState(true);
  const [showDetails, setShowDetails] = useState(false);
  const saved = useSavedScenarios(userId);

  useEffect(() => {
    const controller = new AbortController();
    setIsScoring(true);
    const timer = window.setTimeout(() => {
      simulateScenario(fixed, baseline, scenario, controller.signal)
        .then((data) => {
          setResult(data);
          setError(null);
        })
        .catch((reason: unknown) => {
          if (controller.signal.aborted) return;
          setError(reason instanceof Error ? reason.message : "Unable to score this scenario.");
        })
        .finally(() => {
          if (!controller.signal.aborted) setIsScoring(false);
        });
    }, DEBOUNCE_MS);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [fixed, baseline, scenario]);

  useEffect(() => {
    if (!result) return;
    onSummaryChange?.({
      current_risk_percentage: result.baseline.risk_percentage,
      projected_risk_percentage: result.scenario.risk_percentage,
      risk_change_points: toPoints(result.risk_change),
      current_category: result.baseline.risk_category,
      projected_category: result.scenario.risk_category,
      changes: result.changes.map((change) => ({
        change: change.label,
        from: change.from_value,
        to: change.to_value,
        effect_alone_points: toPoints(change.risk_change_alone),
      })),
      best_first_order: result.pathway.map((step) => step.label),
      safety_warnings: result.safety_warnings
        .filter((warning) => warning.severity !== "info")
        .map((warning) => `${warning.title}: ${warning.message}`),
      prediction_source: result.prediction_source,
    });
  }, [result, onSummaryChange]);

  const update = <Key extends keyof ScenarioInputs>(key: Key, value: ScenarioInputs[Key]) =>
    setScenario((current) => ({ ...current, [key]: value }));

  const setSystolic = (value: number) =>
    setScenario((current) => ({ ...current, systolicBp: value, diastolicBp: Math.min(current.diastolicBp, value - 10) }));
  const setDiastolic = (value: number) =>
    setScenario((current) => ({ ...current, diastolicBp: value, systolicBp: Math.max(current.systolicBp, value + 10) }));

  const presets = useMemo(() => buildPresets(baseline, fixed), [baseline, fixed]);
  const [isFineTuneOpen, setIsFineTuneOpen] = useState(presets.length === 0);
  const healthyWeight = fixed.heightCm
    ? { min: Math.round(18.5 * (fixed.heightCm / 100) ** 2), max: Math.round(24.9 * (fixed.heightCm / 100) ** 2) }
    : null;
  const isPresetActive = (preset: Preset) => {
    const applied = preset.apply(scenario);
    return (
      preset.fields.every((field) => applied[field] === scenario[field]) &&
      preset.fields.some((field) => scenario[field] !== baseline[field])
    );
  };
  const togglePreset = (preset: Preset) =>
    setScenario((current) =>
      isPresetActive(preset)
        ? { ...current, ...Object.fromEntries(preset.fields.map((field) => [field, baseline[field]])) }
        : preset.apply(current),
    );
  const isChanged = <Key extends keyof ScenarioInputs>(key: Key) => scenario[key] !== baseline[key];
  const hasChanges = (Object.keys(baseline) as (keyof ScenarioInputs)[]).some(isChanged);
  const savedPercentage = Math.round(Number(assessment.risk_score ?? 0) * 1000) / 10;
  // Only show warnings once they match the inputs on screen (results are debounced).
  const warnings = result && !isScoring ? result.safety_warnings : [];
  const leverWarnings = (lever: string) =>
    warnings.filter((warning) => warning.lever === lever && warning.severity !== "info");
  const isUnsafe = warnings.some((warning) => warning.severity === "danger");

  const loadScenario = (item: SavedScenario) => {
    setScenario(item.inputs);
    setTab("explore");
  };

  return (
    <section className="grid gap-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <PageIntro />
        {tab === "explore" ? (
          <Button variant="secondary" onClick={() => setScenario(baseline)} disabled={!hasChanges}>
            <RotateCcw className="h-4 w-4" />
            Reset to my values
          </Button>
        ) : null}
      </div>

      <div role="tablist" aria-label="Simulator view" className="inline-flex w-fit rounded-2xl border border-slate-200 bg-slate-50 p-1">
        <TabButton active={tab === "explore"} onClick={() => setTab("explore")}>Explore</TabButton>
        <TabButton active={tab === "compare"} onClick={() => setTab("compare")}>
          Compare{saved.scenarios.length ? ` (${saved.scenarios.length})` : ""}
        </TabButton>
      </div>

      {tab === "compare" ? (
        <CompareView
          scenarios={saved.scenarios}
          fixed={fixed}
          baseline={baseline}
          currentAssessmentId={assessment.assessment_id}
          onLoad={loadScenario}
          onDelete={saved.remove}
          onGoExplore={() => setTab("explore")}
        />
      ) : (
        <>
          <div className="grid gap-6 pb-24 xl:grid-cols-[1.1fr_0.9fr] xl:pb-0">
            <div className="grid content-start gap-6">
              {presets.length ? (
                <Card className="grid gap-4 p-6">
                  <CardHeader
                    title="Start with a suggestion"
                    subtitle="Tap one or more to add them to your scenario. Tap again to remove it."
                  />
                  <div className="grid gap-3 sm:grid-cols-2">
                    {presets.map((preset) => {
                      const active = isPresetActive(preset);
                      return (
                        <button
                          key={preset.id}
                          type="button"
                          aria-pressed={active}
                          onClick={() => togglePreset(preset)}
                          className={`rounded-[20px] border p-4 text-left transition ${
                            active
                              ? "border-cyan-500 bg-cyan-50 ring-2 ring-cyan-100"
                              : "border-slate-200 bg-white hover:border-cyan-200 hover:bg-cyan-50"
                          }`}
                        >
                          <span className="flex items-start justify-between gap-3">
                            <span className="font-bold tracking-tight text-slate-900">{preset.title}</span>
                            <span
                              aria-hidden="true"
                              className={`grid h-6 w-6 shrink-0 place-items-center rounded-full border ${
                                active ? "border-cyan-600 bg-cyan-600 text-white" : "border-slate-300 bg-white"
                              }`}
                            >
                              {active ? <Check className="h-3.5 w-3.5" /> : null}
                            </span>
                          </span>
                          <span className="mt-1 block text-sm leading-6 text-slate-600">{preset.desc}</span>
                        </button>
                      );
                    })}
                  </div>
                </Card>
              ) : null}

              <Card className="p-6">
                <button
                  type="button"
                  aria-expanded={isFineTuneOpen}
                  onClick={() => setIsFineTuneOpen((open) => !open)}
                  className="flex w-full items-center justify-between gap-3 text-left"
                >
                  <span className="flex items-center gap-3">
                    <span className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-cyan-50 text-cyan-700">
                      <SlidersHorizontal aria-hidden="true" className="h-5 w-5" />
                    </span>
                    <span>
                      <span className="block text-lg font-bold tracking-tight text-slate-950">Fine-tune my own numbers</span>
                      <span className="block text-sm text-slate-500">Set your own blood pressure, weight and habits.</span>
                    </span>
                  </span>
                  <ChevronDown aria-hidden="true" className={`h-5 w-5 shrink-0 text-slate-500 transition ${isFineTuneOpen ? "rotate-180" : ""}`} />
                </button>

              {isFineTuneOpen ? (
              <div className="mt-5 grid gap-5">
              <ControlSection title="Health numbers">
                <ControlCard
                  icon={HeartPulse}
                  label="Blood pressure"
                  changed={isChanged("systolicBp") || isChanged("diastolicBp")}
                  was={`${baseline.systolicBp}/${baseline.diastolicBp} mmHg`}
                  warnings={leverWarnings("blood_pressure")}
                >
                  <RangeRow label="Top number (systolic)" value={scenario.systolicBp} min={LIMITS.systolic.min} max={Math.max(LIMITS.systolic.max, baseline.systolicBp)} unit="mmHg" healthy={HEALTHY.systolic} onChange={setSystolic} />
                  <RangeRow label="Bottom number (diastolic)" value={scenario.diastolicBp} min={LIMITS.diastolic.min} max={Math.max(LIMITS.diastolic.max, baseline.diastolicBp)} unit="mmHg" healthy={HEALTHY.diastolic} onChange={setDiastolic} />
                  <small className="text-slate-500">The green band shows a healthy range for most adults, between 90/60 and 120/80.</small>
                </ControlCard>
                <ControlCard
                  icon={Scale}
                  label="Weight"
                  changed={isChanged("weightKg")}
                  was={`${baseline.weightKg} kg`}
                  warnings={leverWarnings("weight")}
                >
                  <RangeRow
                    label="Body weight"
                    value={scenario.weightKg}
                    min={Math.min(LIMITS.weight.min, baseline.weightKg)}
                    max={Math.max(LIMITS.weight.max, baseline.weightKg)}
                    unit="kg"
                    healthy={healthyWeight ?? undefined}
                    onChange={(value) => update("weightKg", value)}
                  />
                  {healthyWeight ? (
                    <small className="text-slate-500">
                      A healthy weight for your height ({fixed.heightCm} cm) is about {healthyWeight.min}–{healthyWeight.max} kg.
                    </small>
                  ) : null}
                  {!hasWeight ? <small className="text-amber-700">No weight was saved with your assessment, so 70 kg is used as a starting point.</small> : null}
                </ControlCard>
                <ControlCard icon={Stethoscope} label="Cholesterol" changed={isChanged("cholesterol")} was={CATEGORY_LABELS[baseline.cholesterol]}>
                  <Segmented value={scenario.cholesterol} options={categoryOptions(baseline.cholesterol)} onChange={(value) => update("cholesterol", value)} />
                </ControlCard>
                <ControlCard icon={Droplets} label="Blood sugar" changed={isChanged("glucose")} was={CATEGORY_LABELS[baseline.glucose]}>
                  <Segmented value={scenario.glucose} options={categoryOptions(baseline.glucose)} onChange={(value) => update("glucose", value)} />
                </ControlCard>
              </ControlSection>

              <ControlSection title="Daily habits">
                <ControlCard icon={Cigarette} label="Smoking" changed={isChanged("smoking")} was={baseline.smoking ? "Smoker" : "Non-smoker"}>
                  <Segmented
                    value={scenario.smoking ? "yes" : "no"}
                    options={[{ value: "no", label: "Non-smoker" }, { value: "yes", label: "Smoker" }]}
                    onChange={(value) => update("smoking", value === "yes")}
                  />
                </ControlCard>
                <ControlCard icon={Activity} label="Physical activity" changed={isChanged("activityLevel")} was={baseline.activityLevel === "low" ? "Not regularly active" : "Regularly active"}>
                  <Segmented
                    value={scenario.activityLevel === "low" ? "low" : "active"}
                    options={[{ value: "low", label: "Not regularly active" }, { value: "active", label: "Regularly active" }]}
                    onChange={(value) =>
                      update("activityLevel", value === "low" ? "low" : baseline.activityLevel === "low" ? "high" : baseline.activityLevel)
                    }
                  />
                </ControlCard>
                <ControlCard icon={Wine} label="Alcohol" changed={isChanged("alcohol")} was={baseline.alcohol ? "Drinks alcohol" : "No alcohol"}>
                  <Segmented
                    value={scenario.alcohol ? "yes" : "no"}
                    options={[{ value: "no", label: "No alcohol" }, { value: "yes", label: "Drinks alcohol" }]}
                    onChange={(value) => update("alcohol", value === "yes")}
                  />
                </ControlCard>
              </ControlSection>

              <p className="rounded-2xl bg-slate-50 p-4 text-sm leading-6 text-slate-500">
                Your age ({fixed.age}), sex{fixed.heightCm ? ` and height (${fixed.heightCm} cm)` : ""} also affect your estimate but cannot be changed here.
              </p>
              </div>
              ) : null}
            </Card>
            </div>

            <Card className="self-start p-6 xl:sticky xl:top-6">
              <div className="flex items-start justify-between gap-3">
                <h3 className="text-xl font-bold tracking-tight text-slate-950">Your result</h3>
                {isScoring ? <Loader2 className="h-5 w-5 shrink-0 animate-spin text-cyan-700" aria-label="Updating" /> : null}
              </div>

              {error && !result ? (
                <div className="mt-5 rounded-2xl border border-red-100 bg-red-50 p-4 text-sm text-red-700">{error}</div>
              ) : null}

              {result ? (
                <div className={`mt-4 grid gap-5 transition-opacity ${isScoring ? "opacity-60" : ""}`}>
                  <Headline result={result} baseline={baseline} scenario={scenario} hasChanges={hasChanges} />

                  {isUnsafe ? (
                    <p className="rounded-2xl border border-red-200 bg-red-50 px-3 py-2 text-sm font-semibold text-red-800">
                      Some numbers in this scenario are outside a safe range, so this is not a target to aim for.
                    </p>
                  ) : null}

                  <RiskIconArray
                    current={result.baseline.risk_percentage}
                    projected={result.scenario.risk_percentage}
                    category={result.scenario.risk_category}
                  />

                  <WhereToStart changes={result.changes} baseline={baseline} scenario={scenario} />

                  <ThingsToCheck warnings={warnings} />

                  <div className="grid gap-2 sm:grid-cols-[1fr_auto] sm:items-start">
                    <SaveScenario
                      key={JSON.stringify(scenario)}
                      disabled={!hasChanges || isScoring}
                      isFull={saved.isFull}
                      defaultName={defaultScenarioName(result, saved.scenarios.length)}
                      onSave={(name) => saved.save(name, assessment.assessment_id, scenario, result)}
                      onOpenCompare={() => setTab("compare")}
                    />
                    <Button variant="ghost" aria-expanded={showDetails} onClick={() => setShowDetails((open) => !open)}>
                      {showDetails ? "Hide technical details" : "Show technical details"}
                      <ChevronDown aria-hidden="true" className={`h-4 w-4 transition ${showDetails ? "rotate-180" : ""}`} />
                    </Button>
                  </div>

                  <div className="grid gap-1.5 border-t border-slate-100 pt-4 text-xs leading-5 text-slate-500">
                    {result.prediction_source === "screening_fallback" ? (
                      <p className="font-semibold text-amber-700">
                        The risk model is unavailable right now, so a simpler formula is used and these numbers are rougher than usual.
                      </p>
                    ) : null}
                    <p>
                      {result.disclaimer} Talk to a healthcare professional before changing any treatment or medication.
                      {assessment.prediction_method === SCORE_CARD_METHOD
                        ? " The simulator uses a more detailed model than your Risk Explorer estimate (it includes weight, cholesterol and activity), so the two numbers can differ."
                        : Math.abs(savedPercentage - result.baseline.risk_percentage) >= 1
                          ? ` Your saved assessment showed ${savedPercentage}%; the simulator re-scores your current values so both numbers are comparable.`
                          : ""}{" "}
                      Questions? Ask the virtual assistant, which can see this scenario.
                    </p>
                  </div>
                </div>
              ) : null}
            </Card>
          </div>

          {result && showDetails ? (
            <div className={`grid gap-6 transition-opacity xl:grid-cols-2 ${isScoring ? "opacity-60" : ""}`}>
              <Card className="grid content-start gap-4 p-6 xl:col-span-2">
                <CardHeader
                  title="Where this sits on the model's risk bands"
                  subtitle="The low, moderate and high bands use the model's own cut-offs."
                />
                <RiskBand
                  current={result.baseline.risk_percentage}
                  projected={result.scenario.risk_percentage}
                  thresholds={thresholdsOf(result)}
                />
              </Card>
              {hasChanges ? (
              <Card className="grid content-start gap-4 p-6">
                <CardHeader
                  title="Best-first pathway"
                  subtitle="Your changes in order of their effect on their own, biggest first. Each bar is re-scored with all earlier changes included."
                />
                <PathwayChart baseline={result.baseline} scenario={result.scenario} pathway={result.pathway} />
                {result.pathway.length > 1 ? (
                  <p className="text-sm leading-6 text-slate-600">
                    Starting with <strong className="text-slate-900">{result.pathway[0].label.toLowerCase()}</strong> has the
                    largest effect. Effects can overlap, so later steps may add less than they would on their own.
                  </p>
                ) : null}
              </Card>
              ) : null}

              <Card className={`grid content-start gap-4 p-6 ${hasChanges ? "" : "xl:col-span-2"}`}>
                <CardHeader
                  title="Why the estimate changes"
                  subtitle="How much each factor pushes the model's estimate up or down, now and in this scenario."
                />
                {result.contributions.length ? (
                  <ContributionChart contributions={result.contributions} />
                ) : (
                  <p className="rounded-2xl bg-slate-50 p-4 text-sm leading-6 text-slate-600">
                    A factor-by-factor breakdown is not available for the current model.
                  </p>
                )}
                {result.scenario_top_factors.length ? (
                  <ul className="grid gap-2">
                    {result.scenario_top_factors.slice(0, 3).map((factor) => (
                      <li key={factor.feature} className="flex items-start gap-3 rounded-2xl bg-slate-50 p-3 text-sm leading-6 text-slate-600">
                        <Badge tone={factor.direction === "increased_risk" ? "amber" : "green"} className="mt-0.5 shrink-0">
                          {factor.direction === "increased_risk" ? "Raises" : "Lowers"}
                        </Badge>
                        <span>{factor.plain_language}</span>
                      </li>
                    ))}
                  </ul>
                ) : null}
                <MethodNote result={result} />
              </Card>
            </div>
          ) : null}

          {result ? <MobileResultBar result={result} hasChanges={hasChanges} isScoring={isScoring} /> : null}
        </>
      )}
    </section>
  );
}

function PageIntro() {
  return (
    <div className="max-w-3xl">
      <p className="text-sm font-semibold text-cyan-700">What-if simulator</p>
      <h2 className="mt-2 text-3xl font-bold tracking-tight text-slate-950 md:text-4xl">Explore how changes may affect your risk</h2>
      <p className="mt-4 text-base leading-7 text-slate-600">
        Adjust your health numbers and habits to see how the risk model's estimate could change. This is an estimate to support planning, not a prediction of what will happen.
      </p>
    </div>
  );
}

function TabButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onClick}
      className={`h-9 rounded-xl px-4 text-sm font-semibold transition ${
        active ? "bg-white text-cyan-700 shadow-sm" : "text-slate-500 hover:text-slate-800"
      }`}
    >
      {children}
    </button>
  );
}

function SaveScenario({
  disabled,
  isFull,
  defaultName,
  onSave,
  onOpenCompare,
}: {
  disabled: boolean;
  isFull: boolean;
  defaultName: string;
  onSave: (name: string) => void;
  onOpenCompare: () => void;
}) {
  const [isNaming, setIsNaming] = useState(false);
  const [name, setName] = useState(defaultName);
  const [justSaved, setJustSaved] = useState(false);

  if (justSaved) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
        <span className="flex items-center gap-2 font-semibold">
          <Check aria-hidden="true" className="h-4 w-4" />
          Scenario saved
        </span>
        <Button variant="secondary" onClick={onOpenCompare}>Compare scenarios</Button>
      </div>
    );
  }

  if (isNaming) {
    return (
      <form
        className="grid gap-2 rounded-2xl border border-slate-200 bg-white p-3"
        onSubmit={(event) => {
          event.preventDefault();
          onSave(name.trim() || defaultName);
          setJustSaved(true);
        }}
      >
        <label className="grid gap-1 text-sm font-semibold text-slate-700">
          Scenario name
          <input className="form-input" value={name} maxLength={60} autoFocus onChange={(event) => setName(event.target.value)} />
        </label>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={() => setIsNaming(false)}>Cancel</Button>
          <Button type="submit">Save</Button>
        </div>
      </form>
    );
  }

  return (
    <div className="grid gap-1.5">
      <Button variant="secondary" disabled={disabled || isFull} onClick={() => setIsNaming(true)}>
        <Bookmark aria-hidden="true" className="h-4 w-4" />
        Save scenario
      </Button>
      {isFull ? (
        <p className="text-xs text-slate-500">You can keep up to {MAX_SAVED_SCENARIOS} scenarios. Delete one in Compare to save another.</p>
      ) : null}
    </div>
  );
}

function MethodNote({ result }: { result: SimulationResult }) {
  const thresholds = thresholdsOf(result);
  const method =
    result.contribution_method === "SHAP"
      ? "SHAP (TreeExplainer)"
      : result.contribution_method === "LINEAR_SHAP"
        ? "linear SHAP (coefficient × standardised input)"
        : result.contribution_method === "COEFFICIENT"
          ? "model coefficients × input"
          : null;
  return (
    <details className="rounded-2xl border border-slate-200 bg-white p-4 text-sm leading-6 text-slate-600">
      <summary className="cursor-pointer font-semibold text-slate-900">How this is calculated</summary>
      <ul className="mt-2 grid list-disc gap-1 pl-5">
        <li>
          Model: {result.model_name ?? "patient risk model"}
          {result.prediction_source === "ml_model" ? ", trained on a public cardiovascular dataset (about 70,000 records)." : "."}
        </li>
        <li>Current and projected values are scored by the same model, so the comparison is like-for-like.</li>
        <li>Each change's own effect is found by applying only that change to your current values and re-scoring.</li>
        <li>The pathway applies changes one at a time, biggest single effect first, and re-scores at every step.</li>
        {method ? <li>Factor bars use {method}. Only direction and relative size are meaningful.</li> : null}
        <li>
          Risk bands: low below {Math.round(thresholds.moderate * 100)}%, moderate from {Math.round(thresholds.moderate * 100)}%, high from{" "}
          {Math.round(thresholds.high * 100)}%. These are prototype cut-offs, not clinical thresholds.
        </li>
        <li>Safety warnings use common screening cut-offs (e.g. below 90/60 mmHg, BMI below 18.5) and are not medical advice.</li>
      </ul>
    </details>
  );
}

function buildPresets(baseline: ScenarioInputs, fixed: FixedInputs): Preset[] {
  const presets: Preset[] = [];

  if (baseline.systolicBp > 120 || baseline.diastolicBp > 80) {
    presets.push({
      id: "bp",
      title: "Blood pressure near 120/80",
      desc: "A common target for many adults; your clinician may set a different one.",
      fields: ["systolicBp", "diastolicBp"],
      apply: (current) => ({ ...current, systolicBp: Math.min(baseline.systolicBp, 120), diastolicBp: Math.min(baseline.diastolicBp, 80) }),
    });
  }
  if (baseline.smoking) {
    presets.push({
      id: "smoking",
      title: "Stop smoking",
      desc: "See the estimated effect of becoming smoke-free.",
      fields: ["smoking"],
      apply: (current) => ({ ...current, smoking: false }),
    });
  }
  if (baseline.activityLevel === "low") {
    presets.push({
      id: "activity",
      title: "Become regularly active",
      desc: "For example, around 150 minutes of brisk walking a week.",
      fields: ["activityLevel"],
      apply: (current) => ({ ...current, activityLevel: "high" }),
    });
  }
  const bmi = bmiFor(baseline.weightKg, fixed.heightCm);
  if (bmi !== null && bmi >= 25) {
    presets.push({
      id: "weight",
      title: "Lose 5% of body weight",
      desc: `About ${Math.round(baseline.weightKg * 0.05)} kg, a gradual and achievable goal for many people.`,
      fields: ["weightKg"],
      apply: (current) => ({ ...current, weightKg: Math.round(baseline.weightKg * 0.95) }),
    });
  }
  if (baseline.cholesterol === "above_normal" || baseline.cholesterol === "well_above_normal") {
    const improved: Category = baseline.cholesterol === "well_above_normal" ? "above_normal" : "normal";
    presets.push({
      id: "cholesterol",
      title: "Improve cholesterol one level",
      desc: `From ${CATEGORY_LABELS[baseline.cholesterol].toLowerCase()} to ${CATEGORY_LABELS[improved].toLowerCase()}.`,
      fields: ["cholesterol"],
      apply: (current) => ({ ...current, cholesterol: improved }),
    });
  }
  return presets;
}

function defaultScenarioName(result: SimulationResult, count: number) {
  const labels = result.pathway.slice(0, 2).map((step) => step.label.split(" /")[0]);
  if (!labels.length) return `Scenario ${count + 1}`;
  return result.pathway.length > 2 ? `${labels.join(" + ")} + more` : labels.join(" + ");
}

function bmiFor(weightKg: number, heightCm: number | null) {
  if (!heightCm) return null;
  return weightKg / (heightCm / 100) ** 2;
}

function categoryOptions(baseline: Category) {
  const options: { value: Category; label: string }[] = [
    { value: "normal", label: CATEGORY_LABELS.normal },
    { value: "above_normal", label: CATEGORY_LABELS.above_normal },
    { value: "well_above_normal", label: CATEGORY_LABELS.well_above_normal },
  ];
  return baseline === "unknown" ? [...options, { value: "unknown" as const, label: CATEGORY_LABELS.unknown }] : options;
}

function toPoints(scoreChange: number) {
  return Math.round(scoreChange * 1000) / 10;
}

/** Small bar pinned to the bottom on narrow screens so the result stays visible while adjusting. */
function MobileResultBar({ result, hasChanges, isScoring }: { result: SimulationResult; hasChanges: boolean; isScoring: boolean }) {
  const next = RISK_LABELS[result.scenario.risk_category];
  return (
    <div className="fixed inset-x-0 bottom-0 z-40 border-t border-slate-200 bg-white/95 py-3 pl-4 pr-20 backdrop-blur xl:hidden">
      <div aria-live="polite" className="flex items-center gap-3 text-sm">
        <span className="text-slate-500">{hasChanges ? "Estimated risk" : "Your estimated risk"}</span>
        <strong className="text-slate-950">
          {hasChanges ? `${result.baseline.risk_percentage}% → ${result.scenario.risk_percentage}%` : `${result.baseline.risk_percentage}%`}
        </strong>
        <Badge tone={next.tone}>{next.label}</Badge>
        {isScoring ? <Loader2 aria-label="Updating" className="h-4 w-4 animate-spin text-cyan-700" /> : null}
      </div>
    </div>
  );
}

function ControlSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="grid gap-3 rounded-[20px] border border-slate-200 bg-slate-50 p-4">
      <h3 className="font-bold tracking-tight text-slate-900">{title}</h3>
      <div className="grid gap-3 2xl:grid-cols-2">{children}</div>
    </section>
  );
}

function ControlCard({
  icon: Icon,
  label,
  changed,
  was,
  warnings = [],
  children,
}: {
  icon: LucideIcon;
  label: string;
  changed: boolean;
  was: string;
  warnings?: SimulationWarning[];
  children: ReactNode;
}) {
  const border = warnings.some((warning) => warning.severity === "danger")
    ? "border-red-300"
    : warnings.length
      ? "border-amber-300"
      : changed
        ? "border-cyan-300"
        : "border-transparent";
  return (
    <div className={`grid content-start gap-3 rounded-2xl border bg-white p-4 ${border}`}>
      <div className="flex items-start justify-between gap-3">
        <span className="flex items-center gap-2 font-bold text-slate-700">
          <Icon className="h-4 w-4 text-cyan-700" />
          {label}
        </span>
        {changed ? <Badge tone="cyan">Was {was}</Badge> : null}
      </div>
      {children}
      {warnings.map((warning) => (
        <WarningItem key={warning.code} warning={warning} compact />
      ))}
    </div>
  );
}

function RangeRow({
  label,
  value,
  min,
  max,
  unit,
  healthy,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  unit: string;
  healthy?: { min: number; max: number };
  onChange: (value: number) => void;
}) {
  const position = (number: number) => `${((Math.max(min, Math.min(max, number)) - min) / (max - min)) * 100}%`;
  const inHealthyRange = healthy ? value >= healthy.min && value <= healthy.max : null;
  return (
    <label className="grid gap-1.5">
      <span className="flex justify-between gap-3 text-sm">
        <span className="text-slate-500">{label}</span>
        <strong className="flex items-center gap-1.5 text-slate-950">
          {inHealthyRange ? <span className="text-xs font-semibold text-emerald-700">Healthy range</span> : null}
          {value} {unit}
        </strong>
      </span>
      <input
        className="w-full accent-cyan-700"
        type="range"
        min={min}
        max={max}
        step={1}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
      />
      {healthy ? (
        <span aria-hidden="true" className="relative mx-2 h-1.5 rounded-full bg-slate-100">
          <span
            className="absolute inset-y-0 rounded-full bg-emerald-400"
            style={{ left: position(healthy.min), width: `calc(${position(healthy.max)} - ${position(healthy.min)})` }}
          />
        </span>
      ) : null}
    </label>
  );
}

function Segmented<Value extends string>({
  value,
  options,
  onChange,
}: {
  value: Value;
  options: { value: Value; label: string }[];
  onChange: (value: Value) => void;
}) {
  return (
    <div className="flex flex-wrap gap-2" role="radiogroup">
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={selected}
            onClick={() => onChange(option.value)}
            className={`rounded-xl border px-3 py-1.5 text-sm font-semibold transition ${
              selected
                ? "border-cyan-700 bg-cyan-700 text-white"
                : "border-slate-200 bg-white text-slate-600 hover:border-cyan-200 hover:bg-cyan-50"
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

