/** Card-shaped placeholder while a what-if is scored, so the card arrives without shifting the thread. */
export function WhatIfSkeleton() {
  return (
    <div role="status" aria-label="Working out the estimate" className="grid min-h-[260px] gap-3 rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm">
      {["w-2/5 h-6", "w-3/5 h-10", "w-full h-1.5", "w-4/5 h-4", "w-full h-10"].map((size) => (
        <span key={size} className={`block rounded-lg bg-slate-100 motion-safe:animate-pulse ${size}`} />
      ))}
    </div>
  );
}
