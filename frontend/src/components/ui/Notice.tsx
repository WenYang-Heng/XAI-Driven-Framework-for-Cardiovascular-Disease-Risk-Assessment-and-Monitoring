import type { HTMLAttributes, ReactNode } from "react";

const toneClasses = {
  soft: "border-cyan-100 bg-cyan-50 text-cyan-800",
  success: "border-emerald-100 bg-emerald-50 text-emerald-800",
  warning: "border-amber-100 bg-amber-50 text-amber-800",
  danger: "border-red-100 bg-red-50 text-red-700",
};

type NoticeProps = HTMLAttributes<HTMLDivElement> & {
  children: ReactNode;
  tone?: keyof typeof toneClasses;
};

export function Notice({ children, tone = "soft", className = "", ...props }: NoticeProps) {
  return (
    <div className={`rounded-2xl border p-4 text-sm leading-6 ${toneClasses[tone]} ${className}`} {...props}>
      {children}
    </div>
  );
}
