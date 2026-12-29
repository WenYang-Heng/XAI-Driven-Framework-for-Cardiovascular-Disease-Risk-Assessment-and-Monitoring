import { AlertCircle, AlertTriangle, Info } from "lucide-react";
import type { AssessmentHistoryItem } from "../assessment-history/AssessmentHistoryPage";
import { BandBar, LEVEL_THEME } from "./RiskScoreCard";
import { SCORE_CARD_BANDS, wholePercent } from "./scoreCard";
import type { TehranAlert, TehranExplanation } from "./tehranResult";

const ALERT_STYLE: Record<TehranAlert["severity"], { box: string; icon: typeof Info }> = {
  urgent: { box: "border-red-200 bg-red-50 text-red-950", icon: AlertCircle },
  warning: { box: "border-amber-200 bg-amber-50 text-amber-950", icon: AlertTriangle },
  info: { box: "border-slate-200 bg-slate-50 text-slate-800", icon: Info },
};

const levelOf = (risk: number) => (risk < SCORE_CARD_BANDS.moderateFrom ? "low" : risk < SCORE_CARD_BANDS.highFrom ? "moderate" : "high");

/** The estimate of the model clinicians use, or why there is no percentage. The category can come from a rule instead of the percentage. */
export function EstimateCard({ item, model }: { item: Pick<AssessmentHistoryItem, "risk_score" | "risk_category" | "assessed_at" | "created_at">; model: TehranExplanation }) {
  const risk = item.risk_score === null ? null : Number(item.risk_score);
  const theme = item.risk_category ? LEVEL_THEME[item.risk_category] : null;
  // A rule made them high risk: the bar would point at a lower group and say the opposite.
  const byRule = risk !== null && item.risk_category !== levelOf(risk);
  const date = item.assessed_at ?? item.created_at;

  return (
    <article className="flex h-full flex-col overflow-hidden rounded-[32px] border border-slate-200 bg-white px-6 py-7 shadow-soft sm:px-7 sm:py-8">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-slate-950 md:text-base">{risk === null ? "Your heart risk" : "Estimated chance of heart disease or a stroke in the next 10 years"}</p>
          {risk === null ? null : <strong className="mt-2 block text-4xl font-semibold tracking-tight text-slate-950 md:text-5xl">{wholePercent(risk)}%</strong>}
          <span className={`mt-3 inline-flex w-fit rounded-full px-4 py-1.5 text-sm font-bold ${theme?.badge ?? "bg-slate-100 text-slate-700"}`}>
            {theme ? `${theme.label} risk` : "Not enough data"}
          </span>
        </div>
        {date ? (
          <div className="shrink-0 rounded-2xl bg-slate-50 px-4 py-2 sm:text-right">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Last assessed</p>
            <p className="mt-1 text-sm font-bold text-slate-700">{new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(date))}</p>
          </div>
        ) : null}
      </div>

      {model.alerts.length ? (
        <ul className="mt-5 grid gap-3">
          {model.alerts.map((alert) => {
            const { box, icon: Icon } = ALERT_STYLE[alert.severity];
            return (
              <li key={alert.code} className={`flex items-start gap-3 rounded-2xl border px-4 py-3 text-sm leading-6 ${box}`}>
                <Icon aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0" />
                <div>
                  <p className="font-bold">{alert.title}</p>
                  <p>{alert.message}</p>
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}

      {risk === null ? null : (
        <>
          <p className="mt-4 leading-7 text-slate-700">
            About <strong className="text-slate-950">{wholePercent(risk)} in 100</strong> people with similar answers develop coronary heart disease, such as a heart attack, have a
            stroke or die from either within 10 years.
          </p>
          {byRule ? null : <BandBar risk={risk} bands={SCORE_CARD_BANDS} cap={0.5} />}
          {byRule || !theme ? null : <p className="mt-6 leading-7 text-slate-800">{theme.message}</p>}
        </>
      )}

      <div className="mt-auto pt-6">
      <div className="flex items-start gap-3 rounded-2xl border border-cyan-100 bg-cyan-50 px-5 py-4 text-sm leading-6 text-cyan-800">
        <AlertCircle aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-cyan-700" />
        <p>
          {risk === null ? "This is for health awareness, not a medical diagnosis." : "This is a model estimate for health awareness, not a medical diagnosis."} If your result is high or you have symptoms such as chest pain, please seek medical advice.
        </p>
      </div>
      </div>
    </article>
  );
}
