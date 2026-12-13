import { BookOpen, ChevronDown } from "lucide-react";
import { Card } from "../../../../components/ui/Card";
import { GUIDANCE, type GuidanceTopic } from "../targets";

/**
 * Layer 2: "How to reach your targets". Educational only: none of these change any number on the page.
 * Topics that match the patient's answers come first and are marked "For you".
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
