import { OctagonAlert, TriangleAlert } from "lucide-react";
import type { ChatbotWhatIf, WhatIfWarning } from "../chatbotApi";

const NOT_A_TARGET = "not a target to aim for";

export const isDanger = (warnings: WhatIfWarning[]) => warnings.some((warning) => warning.severity === "danger");

/** The most serious warning of a result, by name. */
export const warningName = ({ warnings }: ChatbotWhatIf) => (warnings.find((warning) => warning.severity === "danger") ?? warnings[0])?.title;

/** Safety warnings for a scenario, most serious first. Never hidden in a drawer. `isScenario` is false for the saved values themselves.
 * `outdated`: they belong to the values before; not shown, but the space is kept. */
export function WarningBanner({ warnings, isScenario = true, outdated = false }: { warnings: WhatIfWarning[]; isScenario?: boolean; outdated?: boolean }) {
  if (!warnings.length) return null;
  const danger = isDanger(warnings);
  const sorted = [...warnings].sort((a, b) => (a.severity === "danger" ? -1 : 0) - (b.severity === "danger" ? -1 : 0));
  return (
    <div className={`grid gap-1.5 px-4 py-3 text-sm leading-5 ${danger ? "bg-rose-50 text-rose-900" : "bg-amber-50 text-amber-900"} ${outdated ? "invisible" : ""}`} role={danger ? "alert" : undefined}>
      {sorted.map((warning) => (
        <p key={`${warning.code}-${warning.lever ?? "all"}`} className="flex items-start gap-2">
          {warning.severity === "danger" ? (
            <OctagonAlert aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
          ) : (
            <TriangleAlert aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          )}
          <span className="min-w-0">
            <strong className="font-semibold">{warning.title}.</strong> {warning.message}
          </span>
        </p>
      ))}
      {danger && isScenario && !sorted.some((warning) => warning.message.includes(NOT_A_TARGET)) ? <p className="text-xs font-semibold">This is {NOT_A_TARGET}.</p> : null}
    </div>
  );
}
