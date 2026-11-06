import { Button } from "../../../../components/ui/Button";
import { formatShortDate, formatTime } from "../../../../components/scheduling/format";
import type { Slot } from "../../../../lib/appointments/appointmentsService";

type MobileContinueBarProps = {
  slot: Slot | null;
  onContinue: () => void;
};

/** Fixed bottom bar below `lg`, so Continue stays reachable after scrolling through the times. */
export function MobileContinueBar({ slot, onContinue }: MobileContinueBarProps) {
  return (
    // Right padding keeps the Continue button clear of the floating chatbot launcher (bottom-right, 56px).
    <div className="fixed inset-x-0 bottom-0 z-40 border-t border-slate-200 bg-white/95 py-3 pl-4 pr-20 backdrop-blur lg:hidden">
      <div className="mx-auto flex max-w-xl items-center justify-between gap-3">
        <p className="min-w-0 text-sm">
          {slot ? (
            <>
              <span className="block font-semibold text-slate-950">{formatShortDate(slot.starts_at)}</span>
              <span className="text-slate-500">{formatTime(slot.starts_at)}</span>
            </>
          ) : (
            <span className="text-slate-500">Select a time</span>
          )}
        </p>
        <Button onClick={onContinue} disabled={slot === null} className="shrink-0">
          Continue
        </Button>
      </div>
    </div>
  );
}
