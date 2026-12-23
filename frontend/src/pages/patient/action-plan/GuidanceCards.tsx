import { BookOpen, ChevronDown } from "lucide-react";
import { Card } from "../../../components/ui/Card";
import type { AssessmentHistoryItem } from "../assessment-history/AssessmentHistoryPage";
import { BMI_GOAL, GUIDANCE, bmiFor, bpTargetFor, type GuidanceTopic } from "./targets";

/**
 * "How to reach your targets": habits the 8-rule score does not measure (moved from the retired simulator
 * page). Educational only: none of these change any risk number. Topics that match the patient's latest
 * answers come first and are marked "For you". Salt substitutes stay blocked (see targets.ts).
 */
export function GuidanceCards({ relevant }: { relevant: Set<GuidanceTopic> }) {
  const items = GUIDANCE.filter((item) => item.topic !== "smoking" || relevant.has("smoking")).sort(
    (a, b) => Number(relevant.has(b.topic)) - Number(relevant.has(a.topic)),
  );

  return (
    <Card className="grid gap-4 p-6">
      <div className="flex items-start gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-emerald-50 text-emerald-700">
          <BookOpen aria-hidden="true" className="h-5 w-5" />
        </span>
        <div>
          <h3 className="text-lg font-bold tracking-tight text-slate-950">How to reach your targets</h3>
          <p className="mt-1 text-sm leading-6 text-slate-600">
            Evidence-based guidance to help reach your BP and BMI goals — not directly scored by the 8-rule model.
          </p>
        </div>
      </div>
      <div className="grid gap-2 md:grid-cols-2">
        {items.map((item) => (
          <details key={item.topic} className="group rounded-2xl border border-slate-200 bg-white p-4 open:bg-slate-50/60">
            <summary className="flex cursor-pointer list-none items-center justify-between gap-3">
              <span className="flex flex-wrap items-center gap-2 font-semibold text-slate-900">
                {item.title}
                {relevant.has(item.topic) ? (
                  <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">For you</span>
                ) : null}
              </span>
              <ChevronDown aria-hidden="true" className="h-4 w-4 shrink-0 text-slate-400 transition group-open:rotate-180" />
            </summary>
            <div className="mt-2 grid gap-1.5 text-sm leading-6 text-slate-600">
              <p>{item.body}</p>
              {item.effect ? <p className="font-semibold text-slate-700">{item.effect}</p> : null}
              {item.source ? <p className="text-xs text-slate-400">Source: {item.source}</p> : null}
            </div>
          </details>
        ))}
      </div>
    </Card>
  );
}

const number = (value: unknown) => (typeof value === "number" && Number.isFinite(value) ? value : typeof value === "string" && value.trim() && Number.isFinite(Number(value)) ? Number(value) : null);

/** Guidance topics that match the patient's latest assessment ("For you"). */
export function relevantGuidance(item: AssessmentHistoryItem | null | undefined): Set<GuidanceTopic> {
  const topics = new Set<GuidanceTopic>(["eating"]);
  if (!item) return topics;
  if (item.smoking_status === "yes") topics.add("smoking");
  if (item.alcohol_intake === "yes") topics.add("alcohol");
  if (item.activity_level === "low" || item.activity_level === "no") topics.add("activity");
  const bmi = bmiFor(number(item.weight) ?? 0, number(item.height_cm));
  if ((bmi !== null && bmi >= BMI_GOAL) || item.weight_category === "overweight" || item.weight_category === "obese") topics.add("weight");
  const target = bpTargetFor(item.diabetes_history ?? "unsure");
  const systolic = number(item.systolic_bp);
  const diastolic = number(item.diastolic_bp);
  if (
    item.diagnosed_hypertension === "yes" ||
    (systolic !== null && systolic >= target.systolic) ||
    (diastolic !== null && diastolic >= target.diastolic) ||
    item.bp_category === "above_normal" ||
    item.bp_category === "well_above_normal"
  ) {
    topics.add("salt");
  }
  return topics;
}
