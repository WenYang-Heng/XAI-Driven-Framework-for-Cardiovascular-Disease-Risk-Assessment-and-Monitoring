import { Sparkles } from "lucide-react";
import { formatShortDate, formatTime } from "../../../../components/scheduling/format";
import type { Slot } from "../../../../lib/appointments/appointmentsService";

type FirstAvailableBannerProps = {
  slot: Slot | null;
  loading: boolean;
  onSelect: (slot: Slot) => void;
};

export function FirstAvailableBanner({ slot, loading, onSelect }: FirstAvailableBannerProps) {
  if (loading && !slot) {
    return <div aria-hidden="true" className="h-[72px] animate-pulse rounded-2xl bg-slate-100" />;
  }
  if (!slot) return null;

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-cyan-50 px-4 py-3 ring-1 ring-cyan-100">
      <p className="flex items-center gap-2 text-sm font-semibold text-cyan-800">
        <Sparkles aria-hidden="true" className="h-4 w-4" />
        Our first availability
      </p>
      <button
        type="button"
        onClick={() => onSelect(slot)}
        className="min-h-11 rounded-full bg-white px-4 text-sm font-semibold text-cyan-700 shadow-sm ring-1 ring-cyan-200 transition hover:bg-cyan-600 hover:text-white focus:outline-none focus:ring-4 focus:ring-cyan-100"
      >
        {formatShortDate(slot.starts_at)} · {formatTime(slot.starts_at)}
      </button>
    </div>
  );
}
