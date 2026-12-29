import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Link, type LinkProps } from "react-router-dom";

const variantClasses = {
  primary:
    "bg-cyan-600 text-white shadow-[0_1px_2px_rgb(15_23_42/0.08)] hover:bg-cyan-700",
  secondary:
    "border border-slate-200 bg-white text-slate-700 hover:border-cyan-200 hover:bg-cyan-50",
  ghost: "text-slate-600 hover:bg-slate-100 hover:text-slate-950",
  /** Destructive actions (delete, remove, cancel): quiet until hovered, so they don't compete with the primary action. */
  danger: "text-slate-600 hover:bg-red-50 hover:text-red-700 focus:ring-red-100! disabled:hover:bg-transparent disabled:hover:text-slate-600",
};

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  children: ReactNode;
  variant?: keyof typeof variantClasses;
};

const baseClasses =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-2xl px-4 py-2 text-sm font-semibold transition focus:outline-none focus:ring-4 focus:ring-cyan-100 disabled:cursor-not-allowed disabled:opacity-60";

export function Button({
  children,
  variant = "primary",
  className = "",
  ...props
}: ButtonProps) {
  return (
    <button
      className={`${baseClasses} ${variantClasses[variant]} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

/** A link that looks like a button, for actions that open another page. */
export function ButtonLink({ variant = "primary", className = "", ...props }: LinkProps & { variant?: keyof typeof variantClasses }) {
  return <Link className={`${baseClasses} ${variantClasses[variant]} ${className}`} {...props} />;
}
