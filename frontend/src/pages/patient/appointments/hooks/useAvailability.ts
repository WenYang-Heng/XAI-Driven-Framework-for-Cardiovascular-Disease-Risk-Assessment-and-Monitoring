import { useCallback, useEffect, useState } from "react";
import { addMonths, format, startOfMonth } from "date-fns";
import {
  errorMessage,
  getAvailability,
  type Slot,
} from "../../../../lib/appointments/appointmentsService";

type MonthSlots = Record<string, Slot[]>;

const monthKey = (date: Date) => format(date, "yyyy-MM");

/**
 * Open slots for the visible month and the one after it. Months are cached once loaded;
 * `doctorId` is the clinician being booked (left out when rescheduling with the patient's own doctor);
 * `refetch()` clears the cache (e.g. after a SLOT_TAKEN conflict).
 */
export function useAvailability(userId: string, visibleMonth: Date, doctorId?: string) {
  const [months, setMonths] = useState<Record<string, MonthSlots>>({});
  const [firstAvailable, setFirstAvailable] = useState<Slot | null>(null);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  const windowMonths = [startOfMonth(visibleMonth), startOfMonth(addMonths(visibleMonth, 1))];
  const missing = windowMonths.filter((month) => !(monthKey(month) in months));
  const missingKeys = missing.map(monthKey).join(",");

  useEffect(() => {
    if (!missingKeys) return;
    const keys = missingKeys.split(",");
    const from = startOfMonth(new Date(`${keys[0]}-01T00:00:00`));
    const to = addMonths(new Date(`${keys[keys.length - 1]}-01T00:00:00`), 1);
    let active = true;

    getAvailability(userId, from.toISOString(), to.toISOString(), doctorId)
      .then((availability) => {
        if (!active) return;
        const loaded: Record<string, MonthSlots> = Object.fromEntries(keys.map((key) => [key, {}]));
        for (const day of availability.days) {
          const key = day.date.slice(0, 7);
          if (loaded[key]) loaded[key][day.date] = day.slots;
        }
        setMonths((current) => ({ ...current, ...loaded }));
        setFirstAvailable(availability.first_available);
        setHasLoaded(true);
        setError(null);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason, "We couldn't load available times."));
      });

    return () => {
      active = false;
    };
  }, [userId, doctorId, missingKeys, version]);

  const refetch = useCallback(() => {
    setMonths({});
    setError(null);
    setVersion((value) => value + 1);
  }, []);

  const slotsFor = (dateKey: string): Slot[] => months[dateKey.slice(0, 7)]?.[dateKey] ?? [];

  return {
    slotsFor,
    isAvailable: (dateKey: string) => slotsFor(dateKey).length > 0,
    isMonthLoading: (month: Date) => !(monthKey(month) in months) && error === null,
    firstAvailable,
    hasLoaded,
    loading: missing.length > 0 && error === null,
    error,
    refetch,
  };
}

export type AvailabilityState = ReturnType<typeof useAvailability>;
