import type { HTMLAttributes, ReactNode } from "react";
import { useNavigate } from "react-router-dom";

/** Table on a page or in a card. `narrow`: few enough columns to fit a phone without scrolling sideways. */
export function DataTable({ label, head, children, narrow = false, className = "" }: {
  label: string;
  head: string[];
  children: ReactNode;
  narrow?: boolean;
  className?: string;
}) {
  return (
    <div className={`overflow-x-auto rounded-xl border border-slate-200 bg-white ${className}`}>
      <table className={`w-full text-left text-sm ${narrow ? "" : "min-w-[640px]"}`} aria-label={label}>
        <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
          <tr>{head.map((title) => <th key={title} scope="col" className="px-4 py-3 font-semibold">{title}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100 text-slate-700">{children}</tbody>
      </table>
    </div>
  );
}

/** A row that opens a page from anywhere on it. Put a real link in its first cell too, for the keyboard and screen readers. */
export function LinkRow({ to, className = "", children, ...props }: HTMLAttributes<HTMLTableRowElement> & { to: string }) {
  const navigate = useNavigate();
  return (
    <tr
      {...props}
      className={`cursor-pointer transition hover:bg-cyan-50/50 ${className}`}
      onClick={(event) => {
        if (!(event.target as Element).closest("a, button")) navigate(to);
      }}
    >
      {children}
    </tr>
  );
}
