import { addMonths, isAfter, isBefore, startOfMonth } from "date-fns";
import { CalendarX2, ChevronLeft, ChevronRight } from "lucide-react";
import { Card } from "../../../../components/ui/Card";
import { Notice } from "../../../../components/ui/Notice";
import { MonthCalendar } from "../../../../components/scheduling/MonthCalendar";
import { formatDateKeyLong, gmtLabel, toDateKey } from "../../../../components/scheduling/format";
import type { Slot } from "../../../../lib/appointments/appointmentsService";
import type { AvailabilityState } from "../hooks/useAvailability";
import { FirstAvailableBanner } from "./FirstAvailableBanner";
import { TimeSlotGroups } from "./TimeSlotGroups";

type DateTimeStepProps = {
  availability: AvailabilityState;
  visibleMonth: Date;
  onMonthChange: (month: Date) => void;
  lastMonth: Date;
  bookingWindowDays: number;
  selectedDate: string | null;
  onSelectDate: (dateKey: string) => void;
  slot: Slot | null;
  onSelectSlot: (slot: Slot) => void;
  conflict: string | null;
};

const navButtonClass =
  "grid h-11 w-11 place-items-center rounded-2xl border border-slate-200 bg-white text-slate-700 transition hover:border-cyan-200 hover:bg-cyan-50 focus:outline-none focus:ring-4 focus:ring-cyan-100 disabled:cursor-not-allowed disabled:opacity-40";

export function DateTimeStep({
  availability,
  visibleMonth,
  onMonthChange,
  lastMonth,
  bookingWindowDays,
  selectedDate,
  onSelectDate,
  slot,
  onSelectSlot,
  conflict,
}: DateTimeStepProps) {
  const firstMonth = startOfMonth(new Date());
  const nextMonth = addMonths(visibleMonth, 1);
  const canGoBack = isAfter(visibleMonth, firstMonth);
  const canGoForward = isBefore(visibleMonth, lastMonth);
  const daySlots = selectedDate ? availability.slotsFor(selectedDate) : [];
  const noAvailability = availability.hasLoaded && !availability.loading && !availability.firstAvailable;

  const pickFirstAvailable = (first: Slot) => {
    onMonthChange(startOfMonth(new Date(first.starts_at)));
    onSelectDate(toDateKey(new Date(first.starts_at)));
    onSelectSlot(first);
  };

  return (
    <Card className="grid gap-6 p-4 sm:p-6">
      {conflict ? <Notice tone="warning">{conflict}</Notice> : null}
      {availability.error ? (
        <Notice tone="danger">
          {availability.error}{" "}
          <button type="button" onClick={availability.refetch} className="font-semibold underline">
            Try again
          </button>
        </Notice>
      ) : null}

      <FirstAvailableBanner slot={availability.firstAvailable} loading={availability.loading} onSelect={pickFirstAvailable} />

      {noAvailability ? (
        <div className="grid justify-items-center gap-2 rounded-2xl border border-dashed border-slate-200 px-4 py-10 text-center">
          <CalendarX2 aria-hidden="true" className="h-8 w-8 text-slate-400" />
          <p className="font-semibold text-slate-950">No availability in the next {bookingWindowDays} days</p>
          <p className="max-w-sm text-sm text-slate-500">Please check back later or contact the clinic directly.</p>
        </div>
      ) : (
        <>
          <div className="flex items-start gap-2">
            <button type="button" aria-label="Previous month" disabled={!canGoBack} onClick={() => onMonthChange(addMonths(visibleMonth, -1))} className={navButtonClass}>
              <ChevronLeft aria-hidden="true" className="h-5 w-5" />
            </button>
            <div className="grid min-w-0 flex-1 gap-6 md:grid-cols-2">
              <MonthCalendar
                month={visibleMonth}
                selectedDate={selectedDate}
                isAvailable={availability.isAvailable}
                onSelect={onSelectDate}
                loading={availability.isMonthLoading(visibleMonth)}
              />
              <div className="hidden md:block">
                <MonthCalendar
                  month={nextMonth}
                  selectedDate={selectedDate}
                  isAvailable={availability.isAvailable}
                  onSelect={onSelectDate}
                  loading={availability.isMonthLoading(nextMonth)}
                />
              </div>
            </div>
            <button type="button" aria-label="Next month" disabled={!canGoForward} onClick={() => onMonthChange(nextMonth)} className={navButtonClass}>
              <ChevronRight aria-hidden="true" className="h-5 w-5" />
            </button>
          </div>

          <section aria-label="Available times" className="border-t border-slate-100 pt-5">
            {selectedDate ? (
              <>
                <h3 className="font-semibold text-slate-950">{formatDateKeyLong(selectedDate)}</h3>
                <div className="mt-4">
                  {daySlots.length > 0 ? (
                    <TimeSlotGroups slots={daySlots} selected={slot} onSelect={onSelectSlot} />
                  ) : (
                    <p className="text-sm text-slate-500">No times left on this day. Please choose another date.</p>
                  )}
                </div>
              </>
            ) : (
              <p className="text-sm text-slate-500">Choose a date to see available times.</p>
            )}
            <p className="mt-4 text-xs text-slate-500">Times shown in {gmtLabel()} (your device's time zone).</p>
          </section>
        </>
      )}
    </Card>
  );
}
