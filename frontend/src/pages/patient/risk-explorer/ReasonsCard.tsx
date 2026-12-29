import { Check, ChevronDown, Cigarette, CircleHelp, Droplet, FlaskConical, HeartPulse, Info } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Card, CardHeader } from "../../../components/ui/Card";
import type { AssessmentHistoryItem } from "../assessment-history/AssessmentHistoryPage";
import { wholePercent } from "./scoreCard";
import type { TehranExplanation, TehranFactor } from "./tehranResult";

const ICONS: Record<string, LucideIcon> = { smoking: Cigarette, blood_pressure: HeartPulse, glucose: Droplet, cholesterol: FlaskConical, hdl: FlaskConical };

/** A small effect says nothing about whether a reading is healthy, so only not smoking is ticked as good. */
const OTHER_STYLE: Record<"raised" | "neutral" | "good", { box: string; icon: LucideIcon }> = {
  raised: { box: "bg-amber-50 text-amber-950 ring-amber-100", icon: CircleHelp },
  neutral: { box: "bg-slate-50 text-slate-800 ring-slate-200", icon: Info },
  good: { box: "bg-emerald-50 text-emerald-900 ring-emerald-100", icon: Check },
};

/** What raises the estimate above that of a typical person of the same age and sex. Without a comparison, only what the estimate is based on. */
export function ReasonsCard({ item, model }: { item: Pick<AssessmentHistoryItem, "age" | "sex">; model: TehranExplanation }) {
  const raising = model.factors.filter((factor) => factor.applies);
  const others = model.factors.filter((factor) => !factor.applies);
  const person = String(item.sex) === "1" || item.sex === "male" ? "man" : "woman";

  return (
    <Card className="flex flex-col p-6">
      <CardHeader title={model.factors.length ? "What raises your estimate" : "What you can still do"} subtitle={raising.length ? "Biggest first." : undefined} />
      {model.typical_risk !== null ? (
        <p className="mt-3 rounded-2xl bg-slate-50 px-4 py-3 text-sm leading-6 text-slate-700">
          Compared with a typical {person} of {item.age} in the study, whose estimate is <strong className="text-slate-950">{wholePercent(model.typical_risk)}%</strong>. Your age and sex are already part of that number.
        </p>
      ) : null}

      {raising.length ? (
        <ol className="mt-4 grid gap-3">
          {raising.map((factor, index) => (
            <Raising key={factor.key} factor={factor} rank={index + 1} />
          ))}
        </ol>
      ) : (
        <p className="mt-4 leading-7 text-slate-600">
          {model.factors.length
            ? "No individual factor stands out as a major contributor to your estimate."
            : "Not smoking, a healthy blood pressure, cholesterol and blood sugar, and regular activity all help your heart. Your action plan has small steps for each."}
        </p>
      )}

      {others.length ? (
        <div className="mt-5 border-t border-slate-100 pt-4">
          <h3 className="text-sm font-semibold text-slate-700">Other factors considered</h3>
          <ul className="mt-2 grid gap-2">
            {others.map((factor) => {
              const { box, icon: Icon } = OTHER_STYLE[factor.note ? "raised" : factor.key === "smoking" ? "good" : "neutral"];
              return (
              <li key={factor.key} className={`flex items-start gap-2 rounded-2xl px-3 py-2 text-sm leading-6 ring-1 ${box}`}>
                <Icon aria-hidden="true" className="mt-1 h-4 w-4 shrink-0" />
                <span>
                  <span className="font-semibold">{factor.label}:</span> {factor.reading}
                  {factor.note ? <span className="block text-amber-900">{factor.note}</span> : null}
                </span>
              </li>
              );
            })}
          </ul>
        </div>
      ) : null}

      <details className="group mt-5 rounded-2xl border border-slate-200 bg-slate-50 text-sm leading-6 text-slate-600">
        <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-3 font-semibold text-slate-700">
          <Info aria-hidden="true" className="h-4 w-4 text-slate-500" />
          About this estimate
          <ChevronDown aria-hidden="true" className="ml-auto h-4 w-4 transition group-open:rotate-180" />
        </summary>
        <ul className="grid list-disc gap-1.5 px-4 pb-4 pl-9">
          <li>It comes from the same model your clinician uses in this app, with the same answers.</li>
          <li>The model learned from adults in the Tehran Lipid and Glucose Study in Iran. It has not been tested on people in Malaysia, so treat it as a rough guide.</li>
          <li>It uses age, sex, smoking, blood pressure and its medicine, total and HDL cholesterol, fasting glucose, diabetes, and earlier heart disease or stroke.</li>
          <li>Weight, activity, diet and alcohol are not part of the number but still matter. Your action plan covers them.</li>
          <li>Study data: Sardarinia et al. 2016 (doi 10.1371/journal.pone.0167623), CC BY 4.0.</li>
        </ul>
      </details>
    </Card>
  );
}

function Raising({ factor, rank }: { factor: TehranFactor; rank: number }) {
  const Icon = ICONS[factor.key] ?? Info;
  return (
    <li className="flex items-center gap-3 rounded-[20px] border border-cyan-200 bg-cyan-50/40 p-4">
      <span className="relative grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-cyan-100 text-cyan-800">
        <Icon aria-hidden="true" className="h-5 w-5" />
        <span className="absolute -left-1.5 -top-1.5 grid h-5 w-5 place-items-center rounded-full bg-slate-900 text-[11px] font-bold text-white">{rank}</span>
      </span>
      <div className="min-w-0">
        <h3 className="font-bold tracking-tight text-slate-900">{factor.label}</h3>
        <p className="text-sm text-slate-700">{factor.reading}</p>
      </div>
    </li>
  );
}
