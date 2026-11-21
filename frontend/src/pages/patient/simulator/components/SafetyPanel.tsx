import { AlertTriangle, Info, OctagonAlert } from "lucide-react";
import type { SimulationWarning } from "../simulatorApi";

const SEVERITY_STYLES: Record<SimulationWarning["severity"], { box: string; icon: typeof Info; iconClass: string }> = {
  danger: { box: "border-red-200 bg-red-50 text-red-800", icon: OctagonAlert, iconClass: "text-red-600" },
  caution: { box: "border-amber-200 bg-amber-50 text-amber-900", icon: AlertTriangle, iconClass: "text-amber-600" },
  info: { box: "border-slate-200 bg-slate-50 text-slate-700", icon: Info, iconClass: "text-slate-500" },
};

/** One safety/realism warning; `compact` shows the title only (used next to controls and in Compare). */
export function WarningItem({ warning, compact = false }: { warning: SimulationWarning; compact?: boolean }) {
  const style = SEVERITY_STYLES[warning.severity];
  const Icon = style.icon;
  return (
    <div
      role={warning.severity === "danger" ? "alert" : undefined}
      className={`flex items-start gap-2 rounded-2xl border text-sm leading-6 ${style.box} ${compact ? "px-3 py-2" : "p-3"}`}
    >
      <Icon aria-hidden="true" className={`mt-1 h-4 w-4 shrink-0 ${style.iconClass}`} />
      <span>
        <strong className="font-semibold">{warning.title}.</strong> {compact ? null : warning.message}
      </span>
    </div>
  );
}
