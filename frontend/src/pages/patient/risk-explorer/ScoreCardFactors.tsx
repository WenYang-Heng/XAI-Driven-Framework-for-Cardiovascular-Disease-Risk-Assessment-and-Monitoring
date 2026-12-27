import { Check, ChevronDown, CircleHelp, Cigarette, Droplet, FlaskConical, HeartPulse, Hourglass, Info, Scale, User } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Card, CardHeader } from "../../../components/ui/Card";
import { wholePercent, type ScoreCardExplanation, type ScoreCardFactor } from "./scoreCard";

type ScoreCardFactorsProps = {
  card: ScoreCardExplanation;
  /** The assessment's estimate (0-1), used in the "what if" sentences. */
  risk: number;
};

/** Factors shown under "Also checked". Age and sex are left out: not raising it is not news. */
const SHOWN_WHEN_ABSENT = new Set(["smoking", "blood_pressure", "cholesterol", "weight", "glucose"]);
const FIXED_FACTORS = new Set(["age", "sex"]);

const FACTOR_ICONS: Record<string, LucideIcon> = {
  age: Hourglass,
  sex: User,
  smoking: Cigarette,
  blood_pressure: HeartPulse,
  glucose: Droplet,
  cholesterol: FlaskConical,
  weight: Scale,
};

type Kind = "changeable" | "fixed" | "condition";

const KIND_STYLE: Record<Kind, { label: string; card: string; icon: string; badge: string }> = {
  changeable: {
    label: "Changeable",
    card: "border-cyan-200 bg-cyan-50/40",
    icon: "bg-cyan-100 text-cyan-800",
    badge: "bg-cyan-100 text-cyan-800",
  },
  condition: {
    label: "Long-term condition",
    card: "border-amber-200 bg-amber-50/40",
    icon: "bg-amber-100 text-amber-800",
    badge: "bg-amber-100 text-amber-800",
  },
  fixed: {
    label: "Fixed",
    card: "border-slate-200 bg-slate-50",
    icon: "bg-slate-200 text-slate-700",
    badge: "bg-slate-200 text-slate-700",
  },
};

function kindOf(factor: ScoreCardFactor): Kind {
  if (factor.changeable) return "changeable";
  return FIXED_FACTORS.has(factor.key) ? "fixed" : "condition";
}

export function ScoreCardFactors({ card, risk }: ScoreCardFactorsProps) {
  // Biggest contributor first; the order carries the ranking, so no effect words are shown.
  const raising = card.factors.filter((factor) => factor.applies).sort((a, b) => b.weight - a.weight);
  const alsoChecked = card.factors.filter((factor) => !factor.applies && SHOWN_WHEN_ABSENT.has(factor.key));

  return (
    <Card className="flex flex-col p-6">
      <CardHeader title="Top contributing factors" subtitle="Biggest contributor first." />

      {raising.length ? (
        <ol className="mt-5 grid gap-3">
          {raising.map((factor, index) => (
            <RaisingFactor key={factor.key} factor={factor} rank={index + 1} risk={risk} />
          ))}
        </ol>
      ) : (
        <p className="mt-4 leading-7 text-slate-600">None of the things this estimate looks at are raising it.</p>
      )}

      {alsoChecked.length ? <AlsoChecked factors={alsoChecked} /> : null}

      <AboutThisScore isCurrentCard={Boolean(card.card_version)} />
    </Card>
  );
}

function RaisingFactor({ factor, rank, risk }: { factor: ScoreCardFactor; rank: number; risk: number }) {
  const style = KIND_STYLE[kindOf(factor)];
  const Icon = FACTOR_ICONS[factor.key] ?? Info;

  return (
    <li className={`rounded-[20px] border p-4 ${style.card}`}>
      <div className="flex items-start gap-3">
        <span className={`relative grid h-11 w-11 shrink-0 place-items-center rounded-2xl ${style.icon}`}>
          <Icon aria-hidden="true" className="h-5 w-5" />
          <span className="absolute -left-1.5 -top-1.5 grid h-5 w-5 place-items-center rounded-full bg-slate-900 text-[11px] font-bold text-white">
            {rank}
          </span>
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="font-bold tracking-tight text-slate-900">{factor.label}</h3>
          <span className={`mt-1 inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${style.badge}`}>{style.label}</span>
        </div>
      </div>
      {factor.changeable && factor.risk_if_changed !== null && factor.change_hint ? (
        <p className="mt-3 rounded-2xl bg-white px-4 py-3 text-sm leading-6 text-slate-800">
          {factor.change_hint}, your estimate would be about{" "}
          <strong className="text-slate-950">{wholePercent(factor.risk_if_changed)}%</strong> instead of {wholePercent(risk)}%.
        </p>
      ) : null}
      {factor.note ? <p className="mt-3 text-sm leading-6 text-slate-600">{factor.note}</p> : null}
    </li>
  );
}

/** Positive wording for factors that are not adding to the estimate. */
const CLEAR_LABELS: Record<string, string> = {
  smoking: "Not smoking",
  blood_pressure: "No high blood pressure diagnosis or very high reading",
  cholesterol: "Total cholesterol below 5.2 mmol/L",
  weight: "BMI below 25",
  glucose: "Blood sugar below the diabetes range",
};

/** Same factors when an answer was unknown, or (smoking) below the score's 10-a-day line. */
const UNCLEAR_LABELS: Record<string, string> = {
  smoking: "Smoking",
  blood_pressure: "Blood pressure not fully known",
  cholesterol: "Cholesterol not known",
  weight: "Height and weight not known",
  glucose: "Blood sugar not known",
};

/**
 * Factors the estimate checked that are not adding to it. A factor with a note (unknown answer, light smoking)
 * is not good news, so it gets an amber chip with the note instead of a green tick.
 */
function AlsoChecked({ factors }: { factors: ScoreCardFactor[] }) {
  const clear = factors.filter((factor) => !factor.note);
  const unclear = factors.filter((factor) => factor.note);

  return (
    <div className="mt-5 border-t border-slate-100 pt-4">
      <h3 className="text-sm font-semibold text-slate-700">Also checked: not adding to your risk</h3>
      {clear.length ? (
        <ul className="mt-2 flex flex-wrap gap-2">
          {clear.map((factor) => (
            <li key={factor.key} className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-sm font-semibold text-emerald-800 ring-1 ring-emerald-100">
              <Check aria-hidden="true" className="h-4 w-4" />
              {CLEAR_LABELS[factor.key] ?? factor.label}
            </li>
          ))}
        </ul>
      ) : null}
      {unclear.length ? (
        <ul className="mt-2 grid gap-2">
          {unclear.map((factor) => (
            <li key={factor.key} className="rounded-2xl bg-amber-50 px-3 py-2 text-sm leading-6 text-amber-950 ring-1 ring-amber-100">
              <span className="flex items-center gap-1.5 font-semibold">
                <CircleHelp aria-hidden="true" className="h-4 w-4 shrink-0" />
                {UNCLEAR_LABELS[factor.key] ?? factor.label}
              </span>
              <span className="block text-amber-900">{factor.note}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function AboutThisScore({ isCurrentCard }: { isCurrentCard: boolean }) {
  return (
    <details className="group mt-5 rounded-2xl border border-slate-200 bg-slate-50 text-sm leading-6 text-slate-600">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-3 font-semibold text-slate-700">
        <Info aria-hidden="true" className="h-4 w-4 text-slate-500" />
        About this estimate
        <ChevronDown aria-hidden="true" className="ml-auto h-4 w-4 transition group-open:rotate-180" />
      </summary>
      {isCurrentCard ? (
        <ul className="grid list-disc gap-1.5 px-4 pb-4 pl-9">
          <li>Based on 8 factors from the Framingham Heart Study, a long-running study of heart health.</li>
          <li>Estimates the chance of a heart attack or stroke in the next 10 years. A rough guide, not a precise prediction.</li>
          <li>Blood sugar counts as high from 7.0 mmol/L ("well above normal").</li>
          <li>Activity, diet and alcohol aren't included but still matter. Your action plan covers them, and you can ask the Virtual Care Navigator "what if…" questions about your score.</li>
        </ul>
      ) : (
        <ul className="grid list-disc gap-1.5 px-4 pb-4 pl-9">
          <li>Based on 6 questions from the Framingham Heart Study, a long-running study of heart health.</li>
          <li>Estimates the chance of coronary heart disease in the next 10 years. A rough guide, not a precise prediction.</li>
          <li>Blood sugar counts as high from 7.0 mmol/L ("well above normal").</li>
          <li>Cholesterol, weight and activity aren't included but still matter. Your action plan covers them.</li>
        </ul>
      )}
    </details>
  );
}
