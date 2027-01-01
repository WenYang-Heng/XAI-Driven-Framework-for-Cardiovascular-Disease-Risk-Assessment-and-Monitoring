import { AlertTriangle, CircleCheck, OctagonAlert } from "lucide-react";
import type { LucideIcon } from "lucide-react";

/**
 * Shared risk display for patient pages (Risk Explorer best achievable, chat what-if cards): whole percentages,
 * changes as the difference between the two percentages shown (never relative %), natural frequencies, and band pills that pair colour
 * with text and an icon (WCAG 1.4.1). server-api's chatbot_what_if_view.py uses the same rules.
 */

export type RiskBand = "low" | "moderate" | "high";

const BAND_STYLE: Record<RiskBand, { label: string; className: string; icon: LucideIcon }> = {
  low: { label: "Low", className: "border-emerald-200 bg-emerald-50 text-emerald-800", icon: CircleCheck },
  moderate: { label: "Moderate", className: "border-amber-200 bg-amber-50 text-amber-900", icon: AlertTriangle },
  high: { label: "High", className: "border-rose-200 bg-rose-50 text-rose-800", icon: OctagonAlert },
};

/** Whole percent, as on the Risk Explorer (the card is a rough guide; decimals would suggest false precision). */
export function formatPercent(value: number) {
  return value < 0.5 ? "<1%" : `${Math.round(value)}%`;
}

/** "About 15 out of 100 people" for lower-numeracy readers; below 0.5% says fewer than 1. */
export function naturalFrequency(percentage: number) {
  const people = Math.round(percentage);
  return percentage < 0.5 ? "Fewer than 1 out of 100 people" : `About ${people} out of 100 people`;
}

/**
 * The change between two estimates: the difference between the rounded percentages shown on the page, so the
 * numbers always add up (e.g. 85% -> 30% is "55% lower", not 65%). Show it next to both percentages, because
 * "55% lower" alone can be read as a relative change. A real change smaller than one says "Less than 1%".
 */
export function describeChange(fromPercentage: number, toPercentage: number) {
  const whole = Math.round(toPercentage) - Math.round(fromPercentage);
  const exact = toPercentage - fromPercentage;
  if (Math.abs(exact) < 0.05) return { text: "No change on this score", direction: 0 as const };
  const direction = exact < 0 ? (-1 as const) : (1 as const);
  const word = direction < 0 ? "lower" : "higher";
  if (whole === 0) return { text: `Less than 1% ${word}`, direction };
  return { text: `${Math.abs(whole)}% ${word}`, direction };
}

export function RiskPill({ level, compact = false }: { level: RiskBand; compact?: boolean }) {
  const band = BAND_STYLE[level];
  const Icon = band.icon;
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold ${band.className}`}>
      <Icon aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
      {band.label}
      {compact ? null : " risk"}
    </span>
  );
}
