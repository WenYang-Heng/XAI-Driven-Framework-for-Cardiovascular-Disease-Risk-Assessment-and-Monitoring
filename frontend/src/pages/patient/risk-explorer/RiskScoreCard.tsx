import { AlertCircle } from "lucide-react";
import { OLDER_MODEL_BANDS, SCORE_CARD_BANDS, wholePercent } from "./scoreCard";

type RiskLevel = "low" | "moderate" | "high";

type RiskScoreCardProps = {
  /** 0-1 */
  risk: number;
  level: RiskLevel;
  /** True when scored by a FasterRisk score card. */
  isScoreCard: boolean;
  /** The card's outcome, e.g. "10-year chance of a heart attack or stroke". */
  outcome?: string;
  /** Which card scored it; missing on results from the older 6-rule card (coronary heart disease outcome). */
  cardVersion?: string;
  lastAssessedAt?: string | null;
};

export const LEVEL_THEME: Record<RiskLevel, { label: string; badge: string; message: string }> = {
  low: {
    label: "Low",
    badge: "bg-emerald-50 text-emerald-700",
    message: "Your estimate is in the lower range. Keeping up healthy habits helps keep it there.",
  },
  moderate: {
    label: "Moderate",
    badge: "bg-amber-100 text-orange-700",
    message: "Your estimate is in the middle range. The factors below show what is adding to it.",
  },
  high: {
    label: "High",
    badge: "bg-red-50 text-red-700",
    message: "Your estimate is in the higher range. Consider discussing this result with a healthcare professional.",
  },
};

export function RiskScoreCard({ risk, level, isScoreCard, outcome, cardVersion, lastAssessedAt }: RiskScoreCardProps) {
  const theme = LEVEL_THEME[level];
  const percent = isScoreCard ? wholePercent(risk) : Math.round(risk * 1000) / 10;
  const bands = isScoreCard ? SCORE_CARD_BANDS : OLDER_MODEL_BANDS;

  return (
    <article className="flex h-full flex-col overflow-hidden rounded-[32px] border border-slate-200 bg-white shadow-soft">
      <div className="flex h-full flex-col px-6 py-7 sm:px-7 sm:py-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <p className="text-sm font-semibold text-slate-950 md:text-base">
              {isScoreCard ? `Estimated ${outcome ?? "10-year risk"}` : "Probability of developing cardiovascular disease"}
            </p>
            <strong className="mt-2 block text-4xl font-semibold tracking-tight text-slate-950 md:text-5xl">{percent}%</strong>
            <span className={`mt-3 inline-flex w-fit rounded-full px-4 py-1.5 text-sm font-bold ${theme.badge}`}>
              {theme.label} risk
            </span>
          </div>
          {lastAssessedAt ? (
            <div className="shrink-0 rounded-2xl bg-slate-50 px-4 py-2 sm:text-right">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Last assessed</p>
              <p className="mt-1 text-sm font-bold text-slate-700">{formatDate(lastAssessedAt)}</p>
            </div>
          ) : null}
        </div>

        {isScoreCard ? (
          <p className="mt-4 leading-7 text-slate-700">
            About <strong className="text-slate-950">{percent} in 100</strong> people with similar answers{" "}
            {cardVersion
              ? "have a heart attack or stroke within 10 years."
              : "develop coronary heart disease, such as a heart attack, within 10 years."}
          </p>
        ) : (
          <p className="mt-4 text-sm leading-6 text-slate-500">
            This result came from an older model. Retake the assessment for an updated estimate with plain-language factors.
          </p>
        )}

        <BandBar risk={risk} bands={bands} cap={isScoreCard ? 0.5 : 1} />

        <p className="mt-6 leading-7 text-slate-800">{theme.message}</p>

        <div className="mt-6 flex items-start gap-3 rounded-2xl border border-cyan-100 bg-cyan-50 px-5 py-4 text-sm leading-6 text-cyan-900 sm:mt-auto">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-cyan-700" />
          <p className="text-cyan-800">
            This is a model estimate for health awareness, not a medical diagnosis. If your result is high or you have
            symptoms such as chest pain, please seek medical advice.
          </p>
        </div>
      </div>
    </article>
  );
}

/**
 * Low / Moderate / High as three equal segments with the patient's position marked. Each segment is scaled
 * on its own (the boundaries are labelled), so a 12% and a 16% estimate are visibly apart.
 */
export function BandBar({ risk, bands, cap }: { risk: number; bands: { moderateFrom: number; highFrom: number }; cap: number }) {
  const third = 100 / 3;
  const position =
    risk < bands.moderateFrom
      ? (risk / bands.moderateFrom) * third
      : risk < bands.highFrom
        ? third + ((risk - bands.moderateFrom) / (bands.highFrom - bands.moderateFrom)) * third
        : 2 * third + Math.min(1, (risk - bands.highFrom) / (cap - bands.highFrom)) * third;
  const marker = Math.min(98, Math.max(2, position));

  return (
    <div className="mt-6" role="img" aria-label={`Your estimate sits in the ${bandName(risk, bands)} band.`}>
      <div className="relative">
        <div className="grid h-2.5 grid-cols-3 gap-0.5 overflow-hidden rounded-full">
          <span className="bg-emerald-300" />
          <span className="bg-amber-300" />
          <span className="bg-red-300" />
        </div>
        <span
          className="absolute top-1/2 h-5 w-5 -translate-x-1/2 -translate-y-1/2 rounded-full border-[3px] border-white bg-slate-950 shadow-md"
          style={{ left: `${marker}%` }}
        />
      </div>
      <div className="mt-2 grid grid-cols-3 text-center text-xs font-semibold text-slate-600">
        <span>Low</span>
        <span>Moderate</span>
        <span>High</span>
      </div>
      <div className="relative h-4 text-[11px] font-medium text-slate-500">
        <span className="absolute -translate-x-1/2" style={{ left: `${third}%` }}>
          {wholePercent(bands.moderateFrom)}%
        </span>
        <span className="absolute -translate-x-1/2" style={{ left: `${2 * third}%` }}>
          {wholePercent(bands.highFrom)}%
        </span>
      </div>
    </div>
  );
}

function bandName(risk: number, bands: { moderateFrom: number; highFrom: number }) {
  if (risk < bands.moderateFrom) return "low";
  return risk < bands.highFrom ? "moderate" : "high";
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(value));
}
