import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";

type EmptyStateProps = {
  icon: LucideIcon;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  compact?: boolean;
};

/** Friendly empty state: layered icon badge, short title, one line of guidance, optional action. */
export function EmptyState({ icon: Icon, title, children, action, compact = false }: EmptyStateProps) {
  return (
    <div
      className={`grid justify-items-center gap-3 rounded-[20px] border border-dashed border-slate-200 bg-slate-50/60 text-center motion-safe:animate-fade-in ${
        compact ? "px-4 py-6" : "px-6 py-10"
      }`}
    >
      <span aria-hidden="true" className="relative grid place-items-center">
        <span className={`absolute rounded-full bg-cyan-100/60 ${compact ? "h-14 w-14" : "h-20 w-20"}`} />
        <span
          className={`relative grid place-items-center rounded-2xl bg-white text-cyan-700 shadow-sm ring-1 ring-cyan-100 ${
            compact ? "h-10 w-10" : "h-12 w-12"
          }`}
        >
          <Icon className={compact ? "h-5 w-5" : "h-6 w-6"} />
        </span>
      </span>
      <p className={`font-semibold text-slate-950 ${compact ? "mt-1 text-sm" : "mt-2"}`}>{title}</p>
      {children ? <div className={`max-w-sm text-slate-500 ${compact ? "text-xs leading-5" : "text-sm leading-6"}`}>{children}</div> : null}
      {action ? <div className="mt-1">{action}</div> : null}
    </div>
  );
}
