import { useCallback, useEffect, useState } from "react";
import {
  errorMessage,
  getMyDoctor,
  listMyAppointments,
  type Appointment,
  type MyDoctor,
} from "../../../../lib/appointments/appointmentsService";

type MyAppointments = {
  /** null until the patient has chosen a clinician. */
  myDoctor: MyDoctor | null;
  upcoming: Appointment[];
  past: Appointment[];
};

/** The patient's doctor plus upcoming and past sessions, loaded in parallel. */
export function useMyAppointments(userId: string) {
  const [data, setData] = useState<MyAppointments | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let active = true;
    Promise.all([getMyDoctor(userId), listMyAppointments(userId, "upcoming"), listMyAppointments(userId, "past")])
      .then(([myDoctor, upcoming, past]) => {
        if (!active) return;
        setData({ myDoctor, upcoming, past });
        setError(null);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason, "We couldn't load your appointments."));
      });
    return () => {
      active = false;
    };
  }, [userId, version]);

  const refresh = useCallback(() => setVersion((value) => value + 1), []);

  return { data, error, loading: data === null && error === null, refresh };
}
