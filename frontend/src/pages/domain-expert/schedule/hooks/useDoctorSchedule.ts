import { useCallback, useEffect, useState } from "react";
import { addDays, endOfDay, max, min, startOfDay } from "date-fns";
import {
  errorMessage,
  getAvailabilitySettings,
  getDoctorProfile,
  getDoctorSchedule,
  listExceptions,
  type AvailabilityException,
  type AvailabilitySettings,
  type Doctor,
  type ScheduleAppointment,
} from "../../../../lib/appointments/appointmentsService";

type DoctorSchedule = {
  doctor: Doctor;
  appointments: ScheduleAppointment[];
  availability: AvailabilitySettings;
  exceptions: AvailabilityException[];
};

/** Everything the schedule page needs, loaded in parallel. Always includes today for the agenda. */
export function useDoctorSchedule(doctorUserId: string, days: Date[]) {
  const [data, setData] = useState<DoctorSchedule | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  const from = min([startOfDay(days[0]), startOfDay(new Date())]).toISOString();
  const to = max([addDays(startOfDay(days[days.length - 1]), 1), endOfDay(new Date())]).toISOString();

  useEffect(() => {
    let active = true;
    Promise.all([
      getDoctorProfile(doctorUserId),
      getDoctorSchedule(doctorUserId, from, to),
      getAvailabilitySettings(doctorUserId),
      listExceptions(doctorUserId),
    ])
      .then(([doctor, appointments, availability, exceptions]) => {
        if (!active) return;
        setData({ doctor, appointments, availability, exceptions });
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
