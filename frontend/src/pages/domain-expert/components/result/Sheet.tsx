import type { ReactNode } from 'react';

/** The result reads as one report: a single sheet whose sections are separated by thin lines. */
export function Sheet({ children }: { children: ReactNode }) {
  return (
    <div className="divide-y divide-slate-200 rounded-xl border border-slate-300 bg-white tabular-nums text-slate-900 [print-color-adjust:exact] print:rounded-none print:border-x-0">
      {children}
    </div>
  );
}

export function SheetSection({ id, title, children, className = "" }: { id?: string; title?: string; children: ReactNode; className?: string }) {
  return (
    <section id={id} className={`scroll-mt-20 break-inside-avoid px-5 py-6 sm:px-8 sm:py-7 print:px-0 print:py-4 ${className}`}>
      {title ? <h2 className="text-lg font-semibold text-slate-950">{title}</h2> : null}
      {children}
    </section>
  );
}
