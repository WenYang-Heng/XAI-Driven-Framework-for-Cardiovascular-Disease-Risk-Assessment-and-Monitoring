import { CheckCircle2, Circle, CircleDashed, Sparkles } from 'lucide-react';
import type { FeatureKey, RiskLevel, ScoreCard, ScoreCardResult } from '../types';
import { featureMeta } from '../constants';
import { percent, riskLabel } from '../utils';
import { Card, CardHeader } from '../../../components/ui/Card';

/** Apply the card to any set of inputs, the same way the ML service does: a rule applies when value >= threshold. */
type AppliedLine = ScoreCardResult["lines"][number] & { known: boolean };

export function applyScoreCard(
  card: ScoreCard,
  values: Partial<Record<FeatureKey, number | null>>,
): { total_points: number; lines: AppliedLine[]; complete: boolean } {
  const lines = card.items.map((item) => {
    const value = values[item.feature as FeatureKey];
    return { ...item, applies: value !== null && value !== undefined && value >= item.threshold, known: value !== null && value !== undefined };
  });
  return {
    lines,
    total_points: lines.reduce((sum, line) => sum + (line.applies ? line.points : 0), 0),
    complete: lines.every((line) => line.known),
  };
}

export function scoreCardRisk(card: ScoreCard, totalPoints: number) {
  return 1 / (1 + Math.exp(-(card.intercept + totalPoints) / card.multiplier));
}

/** Risk band for a total, from the card's point ranges (the same rule the ML service uses). */
export function bandForPoints(card: ScoreCard, points: number): RiskLevel {
  const band = card.bands.find((item) => points >= item.min_points && (item.max_points === null || points <= item.max_points));
  return band?.level ?? "low";
}

/** The score-table row a total falls in, with its observed 10-year CVD rate (training patients). */
export function groupForPoints(card: ScoreCard, points: number) {
  return card.score_table.find((row) => points >= row.min_points && (row.max_points === null || points <= row.max_points)) ?? null;
}

export function bandRange(band: ScoreCard["bands"][number]) {
  return band.max_points === null ? `${band.min_points}+ pts` : `${band.min_points}–${band.max_points} pts`;
}

const bandText: Record<RiskLevel, string> = { low: "text-emerald-600", moderate: "text-amber-600", high: "text-red-600" };
const bandFill: Record<RiskLevel, string> = { low: "bg-emerald-200", moderate: "bg-amber-200", high: "bg-red-200" };
const bandDot: Record<RiskLevel, string> = { low: "bg-emerald-500", moderate: "bg-amber-500", high: "bg-red-500" };

/** Headline result for a score-card assessment: points, band, and how often patients with that score had a CVD event. */
export function ScoreResult({ result, card }: { result: ScoreCardResult; card: ScoreCard | null }) {
  const band = result.band ?? (card ? bandForPoints(card, result.total_points) : "low");
  const maxPoints = card ? card.items.reduce((sum, item) => sum + Math.max(0, item.points), 0) : 18;
  const position = (points: number) => `${(Math.min(points, maxPoints) / maxPoints) * 100}%`;
  // Results saved before the score table existed don't carry it; look the group up on the card instead.
  const group = card ? groupForPoints(card, result.total_points) : null;
  const observed =
    result.observed_risk !== null && result.observed_risk !== undefined
      ? { label: result.group_label, rate: result.observed_risk, ciLow: result.observed_ci_low, ciHigh: result.observed_ci_high, patients: result.group_patients }
      : group
        ? { label: group.label, rate: group.training.rate, ciLow: group.training.ci_low, ciHigh: group.training.ci_high, patients: group.training.patients }
        : null;

  return (
    <div>
      <p className="text-xs font-bold uppercase tracking-wide text-slate-500">Points score</p>
      <div className="mt-2 flex items-baseline gap-3">
        <span className="text-6xl font-bold text-slate-950">{result.total_points}</span>
        <span className="text-lg text-slate-500">/ {maxPoints} points</span>
      </div>
      <p className={`mt-1 text-xl font-bold ${bandText[band]}`}>{riskLabel(band)} risk</p>

      {card ? (
        <div className="mt-5">
          <div className="relative h-3 rounded-full">
            {card.bands.map((item) => (
              <div
                key={item.level}
                className={`absolute inset-y-0 ${bandFill[item.level]} ${item.min_points === 0 ? "rounded-l-full" : ""} ${item.max_points === null ? "rounded-r-full" : ""}`}
                style={{ left: position(item.min_points), right: item.max_points === null ? 0 : `calc(100% - ${position(item.max_points + 1)})` }}
              />
            ))}
            <span
              className="absolute top-1/2 h-5 w-5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-slate-950"
              style={{ left: position(result.total_points) }}
            />
          </div>
          <div className="mt-3 grid grid-cols-3 gap-2 text-xs">
            {card.bands.map((item) => (
              <span key={item.level} className="flex items-center gap-1.5 text-slate-600">
                <span className={`h-2 w-2 rounded-full ${bandDot[item.level]}`} />
                {riskLabel(item.level)} {bandRange(item)}
              </span>
            ))}
          </div>
        </div>
      ) : null}

      {observed ? (
        <p className="mt-5 rounded-2xl bg-slate-50 p-4 text-sm leading-6 text-slate-700">
          Patients scoring <strong>{observed.label}</strong>: <strong>{percent(observed.rate)}</strong> had a CVD event within 10 years
          <span className="text-slate-500"> (95% CI {percent(observed.ciLow)}–{percent(observed.ciHigh)}, n = {observed.patients})</span>
        </p>
      ) : null}
    </div>
  );
}

/** One patient's FasterRisk card: which rules they meet and the points each adds. */
export function ScoreCardBreakdown({ card }: { card: ScoreCardResult }) {
  return (
    <div className="mt-5 space-y-3">
      <ul className="space-y-2">
        {card.lines.map((line) => (
          <li
            key={`${line.feature}-${line.threshold}`}
            className={`flex items-center justify-between gap-4 rounded-2xl border p-4 ${line.applies ? "border-orange-200 bg-orange-50" : "border-slate-200"}`}
          >
            <div className="flex items-center gap-3">
              {line.applies ? (
                <CheckCircle2 className="h-5 w-5 shrink-0 text-orange-600" />
              ) : (
                <Circle className="h-5 w-5 shrink-0 text-slate-300" />
              )}
              <p className={`font-semibold ${line.applies ? "text-slate-900" : "text-slate-400"}`}>{line.label}</p>
            </div>
            <p className={`text-sm font-bold ${line.applies ? "text-orange-700" : "text-slate-400"}`}>
              {line.applies ? `+${line.points}` : "0"} <span className="font-normal">/ {line.points} pts</span>
            </p>
          </li>
        ))}
      </ul>
      <div className="flex items-center justify-between rounded-2xl bg-slate-900 p-4 text-white">
        <p className="font-semibold">Total score</p>
        <p className="text-lg font-bold">
          {card.total_points} points{card.band ? ` · ${riskLabel(card.band)}` : ""}
        </p>
      </div>
    </div>
  );
}

/** The whole FasterRisk card: rules, points, and what each total means. */
export function ScoreCardPanel({ card }: { card: ScoreCard }) {
  return (
    <Card className="p-6">
      <CardHeader
        title="The score card"
        subtitle="FasterRisk (Liu et al., NeurIPS 2022)"
      />
      <div className="mt-5 grid gap-6 lg:grid-cols-2">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-left text-slate-500">
              <th className="py-2 font-semibold">If the patient…</th>
              <th className="py-2 text-right font-semibold">Points</th>
            </tr>
          </thead>
          <tbody>
            {card.items.map((item) => (
              <tr key={`${item.feature}-${item.threshold}`} className="border-b border-slate-100">
                <td className="py-2 text-slate-800">{item.label}</td>
                <td className="py-2 text-right font-bold text-slate-950">{item.points > 0 ? `+${item.points}` : item.points}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="space-y-2">
          {card.bands.map((band) => (
            <div key={band.level} className="flex items-center justify-between rounded-2xl bg-slate-50 px-4 py-3 text-sm">
              <span className="flex items-center gap-2 font-semibold text-slate-900">
                <span className={`h-2.5 w-2.5 rounded-full ${bandDot[band.level]}`} />
                {riskLabel(band.level)} risk
              </span>
              <span className="text-slate-600">{bandRange(band)}</span>
            </div>
          ))}
        </div>
      </div>

      <h3 className="mt-8 text-sm font-bold text-slate-900">Observed 10-year CVD events by score</h3>
      <div className="mt-3 overflow-x-auto rounded-[18px] border border-slate-200">
        <table className="w-full min-w-[640px] text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3 font-bold">Points</th>
              <th className="px-4 py-3 font-bold">Band</th>
              <th className="px-4 py-3 font-bold">Training patients</th>
              <th className="px-4 py-3 font-bold">Test patients</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {card.score_table.map((row) => (
              <tr key={row.label}>
                <td className="px-4 py-3 font-semibold text-slate-900">{row.label}</td>
                <td className={`px-4 py-3 font-semibold ${bandText[row.band]}`}>{riskLabel(row.band)}</td>
                <td className="px-4 py-3 text-slate-700">
                  {percent(row.training.rate, 1)} <span className="text-xs text-slate-500">({percent(row.training.ci_low)}–{percent(row.training.ci_high)}, n = {row.training.patients})</span>
                </td>
                <td className="px-4 py-3 text-slate-700">
                  {percent(row.test.rate, 1)} <span className="text-xs text-slate-500">({percent(row.test.ci_low)}–{percent(row.test.ci_high)}, n = {row.test.patients})</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-xs text-slate-500">
        Reference: {card.reference.name}, {card.reference.citation}. Test AUC {card.reference.test_auc.toFixed(3)} vs score card {card.reference.card_test_auc.toFixed(3)}.
      </p>
    </Card>
  );
}

/** Score card beside the input form: points add up as the clinician types, before the assessment is run. */
export function LiveScoreCard({ card, values }: { card: ScoreCard | null; values: Partial<Record<FeatureKey, number | null>> }) {
  if (!card) {
    return null;
  }
  const result = applyScoreCard(card, values);
  const level = bandForPoints(card, result.total_points);
  const group = groupForPoints(card, result.total_points);
  const tone = bandText[level];

  return (
    <div className="rounded-[22px] border border-slate-200 bg-white p-5 shadow-soft">
      <p className="flex items-center gap-2 text-sm font-bold text-slate-900">
        <Sparkles className="h-4 w-4 text-cyan-600" />
        Live score card
      </p>
      <ul className="mt-4 space-y-1.5">
        {result.lines.map((line) => {
          const known = line.known;
          return (
            <li key={`${line.feature}-${line.threshold}`} className="flex items-center justify-between gap-3 text-sm">
              <span className={`flex items-center gap-2 ${line.applies ? "font-semibold text-slate-900" : "text-slate-400"}`}>
                {line.applies ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-orange-600" />
                ) : known ? (
                  <Circle className="h-4 w-4 shrink-0 text-slate-300" />
                ) : (
                  <CircleDashed className="h-4 w-4 shrink-0 text-slate-300" />
                )}
                {line.label}
              </span>
              <span className={`font-bold ${line.applies ? "text-orange-700" : "text-slate-300"}`}>{line.applies ? `+${line.points}` : "0"}</span>
            </li>
          );
        })}
      </ul>
      <div className="mt-4 rounded-2xl bg-slate-50 p-4">
        <div className="flex items-baseline justify-between">
          <span className={`text-sm font-bold ${tone}`}>{riskLabel(level)} risk</span>
          <span className="text-2xl font-bold text-slate-950">{result.total_points} pts</span>
        </div>
        {group ? <p className="mt-1 text-xs text-slate-500">{percent(group.training.rate)} of patients scoring {group.label} had a CVD event in 10 years</p> : null}
      </div>
      {!result.complete ? (
        <p className="mt-3 text-xs text-slate-500">
          Missing: {result.lines.filter((line) => !line.known).map((line) => featureMeta[line.feature as FeatureKey]?.label ?? line.feature).filter((label, index, all) => all.indexOf(label) === index).join(", ")}
        </p>
      ) : null}
    </div>
  );
}

/** Small mg/dL ⇄ mmol/L switch for the lab fields. */
export function LabUnitToggle({ unit, onChange }: { unit: "mg/dL" | "mmol/L"; onChange: (unit: "mg/dL" | "mmol/L") => void }) {
  return (
    <div className="inline-flex rounded-2xl bg-slate-100 p-1 text-xs font-semibold">
      {(["mg/dL", "mmol/L"] as const).map((option) => (
        <button
          key={option}
          type="button"
          onClick={() => onChange(option)}
          className={`rounded-xl px-3 py-1.5 transition ${unit === option ? "bg-white text-slate-900 shadow-sm" : "text-slate-500"}`}
        >
          {option}
        </button>
      ))}
    </div>
  );
}
