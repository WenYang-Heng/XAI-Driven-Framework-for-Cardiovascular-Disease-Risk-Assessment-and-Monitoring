import { useCallback, useEffect, useState } from "react";
import { addDays, endOfDay, max, min, startOfDay } from "date-fns";
import {
  errorMessage,
  getDoctorScheduleBundle,
  type DoctorScheduleBundle,
} from "../../../../lib/appointments/appointmentsService";

/** Everything the schedule page needs, in one request. Always includes today for the agenda. */
export function useDoctorSchedule(doctorUserId: string, days: Date[]) {
  const [data, setData] = useState<DoctorScheduleBundle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  const from = min([startOfDay(days[0]), startOfDay(new Date())]).toISOString();
  const to = max([addDays(startOfDay(days[days.length - 1]), 1), endOfDay(new Date())]).toISOString();

  useEffect(() => {
    let active = true;
    getDoctorScheduleBundle(doctorUserId, from, to)
      .then((schedule) => {
        if (!active) return;
        setData(schedule);
        setError(null);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason, "We couldn't load your schedule."));
      });
    return () => {
      active = false;
    };
  }, [doctorUserId, from, to, version]);

  const refresh = useCallback(() => setVersion((value) => value + 1), []);

  return { data, error, loading: data === null && error === null, refresh };
}
