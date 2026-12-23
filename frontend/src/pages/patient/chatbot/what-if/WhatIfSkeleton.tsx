/** Card-shaped placeholder while a what-if is scored, so the card arrives without shifting the thread. */
export function WhatIfSkeleton() {
  return (
    <div role="status" aria-label="Working out the estimate" className="grid min-h-[230px] content-start gap-4 rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm">
      {["w-3/5 h-5", "w-full h-3", "w-full h-3", "w-2/5 h-4", "w-4/5 h-4", "w-2/5 h-11"].map((size, index) => (
        <span key={index} className={`block rounded-lg bg-slate-100 motion-safe:animate-pulse ${size}`} />
      ))}
    </div>
  );
}
