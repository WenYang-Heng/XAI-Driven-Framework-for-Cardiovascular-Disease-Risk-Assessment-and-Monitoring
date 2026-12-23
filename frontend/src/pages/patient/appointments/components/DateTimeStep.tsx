import { addMonths, format, isAfter, isBefore, startOfMonth } from "date-fns";
import { CalendarDays, CalendarX2, ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "../../../../components/ui/Button";
import { Card } from "../../../../components/ui/Card";
import { Notice } from "../../../../components/ui/Notice";
import { EmptyState } from "../../../../components/scheduling/EmptyState";
import { MonthCalendar } from "../../../../components/scheduling/MonthCalendar";
import { formatDayDate, fromDateKey } from "../../../../components/scheduling/format";
import type {
  Appointment,
  MyDoctor,
  Slot,
} from "../../../../lib/appointments/appointmentsService";
import type { AvailabilityState } from "../hooks/useAvailability";
import { BookingDoctorPanel } from "./BookingDoctorPanel";
import { TimeSlotGroups } from "./TimeSlotGroups";
import type { VisitDetails } from "./visitDetails";

type DateTimeStepProps = {
  myDoctor: MyDoctor;
  details: VisitDetails;
  original?: Appointment;
  availability: AvailabilityState;
  visibleMonth: Date;
  onMonthChange: (month: Date) => void;
  lastMonth: Date;
  selectedDate: string | null;
  onSelectDate: (dateKey: string) => void;
  slot: Slot | null;
  onSelectSlot: (slot: Slot) => void;
  conflict: string | null;
  /** Optional hint shown above the calendar, e.g. a suggested follow-up window. */
  suggestion?: string | null;
  onContinue: () => void;
};

const navButtonClass =
  "grid h-11 w-11 place-items-center rounded-2xl border border-slate-200 bg-white text-slate-700 transition hover:border-cyan-200 hover:bg-cyan-50 focus:outline-none focus:ring-4 focus:ring-cyan-100 disabled:cursor-not-allowed disabled:opacity-40";

/** One container: doctor details, calendar and available times side by side on wide screens. */
export function DateTimeStep({
  myDoctor,
  details,
  original,
  availability,
  visibleMonth,
  onMonthChange,
  lastMonth,
  selectedDate,
  onSelectDate,
  slot,
  onSelectSlot,
  conflict,
  suggestion,
  onContinue,
}: DateTimeStepProps) {
  const firstMonth = startOfMonth(new Date());
  const nextMonth = addMonths(visibleMonth, 1);
  const canGoBack = isAfter(visibleMonth, firstMonth);
  const canGoForward = isBefore(visibleMonth, lastMonth);
  const daySlots = selectedDate ? availability.slotsFor(selectedDate) : [];
  const noAvailability =
    availability.hasLoaded &&
    !availability.loading &&
    !availability.firstAvailable;

  return (
    <Card className="grid gap-6 p-4 sm:p-6">
      {suggestion ? <Notice>{suggestion}</Notice> : null}
      {conflict ? <Notice tone="warning">{conflict}</Notice> : null}
      {availability.error ? (
        <Notice tone="danger">
          {availability.error}{" "}
          <button
            type="button"
            onClick={availability.refetch}
            className="font-semibold underline"
          >
            Try again
          </button>
        </Notice>
      ) : null}

      {/* Three columns from xl (doctor | calendar | times); below that the times drop under the first two. */}
      <div className="grid gap-6 md:grid-cols-[minmax(0,220px)_minmax(0,1fr)] md:gap-x-8 xl:grid-cols-[minmax(0,220px)_minmax(0,22rem)_minmax(0,1fr)]">
        <BookingDoctorPanel
          myDoctor={myDoctor}
          details={details}
          original={original}
        />

        <div className="min-w-0 border-t border-slate-100 pt-6 md:border-l md:border-t-0 md:pl-8 md:pt-0">
          {noAvailability ? (
            <EmptyState icon={CalendarX2} title={`No availability in the next ${myDoctor.policy.booking_window_days} days`}>
              Please check back later or contact the clinic directly.
            </EmptyState>
          ) : (
            <div className="mx-auto w-full max-w-sm">
              <div className="flex items-center justify-between gap-2">
                <button
                  type="button"
                  aria-label="Previous month"
                  disabled={!canGoBack}
                  onClick={() => onMonthChange(addMonths(visibleMonth, -1))}
                  className={navButtonClass}
                >
                  <ChevronLeft aria-hidden="true" className="h-5 w-5" />
                </button>
                <h3
                  aria-live="polite"
                  className="text-sm font-semibold text-slate-950"
                >
                  {format(visibleMonth, "MMMM yyyy")}
                </h3>
                <button
                  type="button"
                  aria-label="Next month"
                  disabled={!canGoForward}
                  onClick={() => onMonthChange(nextMonth)}
                  className={navButtonClass}
                >
                  <ChevronRight aria-hidden="true" className="h-5 w-5" />
                </button>
              </div>
              <MonthCalendar
                month={visibleMonth}
                selectedDate={selectedDate}
                isAvailable={availability.isAvailable}
                onSelect={onSelectDate}
                loading={availability.isMonthLoading(visibleMonth)}
              />
            </div>
          )}
        </div>

        {noAvailability ? null : (
          <section
            aria-label="Available times"
            className="flex min-w-0 flex-col border-t border-slate-100 pt-5 md:col-span-2 xl:col-span-1 xl:border-l xl:border-t-0 xl:pl-6 xl:pt-0"
          >
            {selectedDate ? (
              <>
                <h3 className="font-semibold text-slate-950">
                  {formatDayDate(fromDateKey(selectedDate))}
                </h3>
                {/* On xl the list scrolls inside the column so it never outgrows the calendar beside it. */}
                <div className="mt-4 xl:max-h-[380px] xl:overflow-y-auto xl:pr-1">
                  {daySlots.length > 0 ? (
                    <TimeSlotGroups
                      slots={daySlots}
                      selected={slot}
                      onSelect={onSelectSlot}
                    />
                  ) : (
                    <p className="text-sm text-slate-500">
                      No times left on this day. Please choose another date.
                    </p>
                  )}
                </div>
              </>
            ) : (
              <div className="flex flex-1 items-center">
                <div className="w-full">
                  <EmptyState icon={CalendarDays} title="Pick a date" compact>
                    Days with open times are highlighted on the calendar.
                  </EmptyState>
                </div>
              </div>
            )}

            {/* Desktop only; below `lg` the fixed MobileContinueBar takes over. */}
            {selectedDate ? (
              <div className="mt-auto hidden gap-3 pt-5 lg:grid">
                <Button
                  onClick={onContinue}
                  disabled={slot === null}
                  className="w-full"
                >
                  Continue
                </Button>
              </div>
            ) : null}
          </section>
        )}
      </div>
    </Card>
  );
}
