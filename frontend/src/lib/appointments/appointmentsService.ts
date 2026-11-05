import { AppointmentError } from "./errors";
import type { MockState } from "./mockData";
import { createId, getState, resetMockData, updateState } from "./mockStore";
import { generateSlots, isWithinWorkingHours } from "./slots";
import type {
  Appointment,
  AppointmentScope,
  AppointmentUpdate,
  Availability,
  AvailabilityChange,
  AvailabilityDay,
  AvailabilityException,
  AvailabilitySettings,
  AvailabilitySettingsInput,
  BookingInput,
  Doctor,
  DoctorPatient,
  ExceptionInput,
  MyDoctor,
  ScheduleAppointment,
} from "./types";

// The only module the UI imports for appointments. Each function has the signature the real API will
// expose; when the backend exists, replace the `// TODO: real API` branches and delete the mock layer.

export type * from "./types";
export { AppointmentError, errorMessage, isAppointmentError } from "./errors";
/** Pure helper (no data access) used to shade working hours in the doctor's calendar. */
export { getWorkingRanges } from "./slots";

export const isMockAppointments = (import.meta.env?.VITE_USE_MOCK_APPOINTMENTS ?? "true") !== "false";

const MOCK_DELAY_MS = 300;
const HOUR = 3_600_000;
const TIME_PATTERN = /^([01]\d|2[0-3]):[0-5]\d$/;
const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

async function mock<T>(run: () => T): Promise<T> {
  await new Promise((resolve) => setTimeout(resolve, MOCK_DELAY_MS));
  return structuredClone(run());
}

function realApiPending(): never {
  throw new AppointmentError(
    "NOT_IMPLEMENTED",
    "The appointments API is not available yet. Set VITE_USE_MOCK_APPOINTMENTS=true to use demo data.",
  );
}

const browserTimeZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;
const nowIso = () => new Date().toISOString();

// ---------- Mock helpers ----------

function doctorForPatient(state: MockState, userId: string): Doctor {
  const assignment = state.assignments.find((item) => item.patient_id === userId);
  return state.doctors.find((doctor) => doctor.doctor_id === assignment?.doctor_id) ?? state.doctors[0];
}

/** Any signed-in domain expert acts as the first demo doctor unless their id is a demo doctor id. */
function doctorForUser(state: MockState, doctorUserId: string): Doctor {
  return state.doctors.find((doctor) => doctor.doctor_id === doctorUserId) ?? state.doctors[0];
}

function scheduleFor(state: MockState, doctorId: string) {
  const settings = state.settings.find((item) => item.doctor_id === doctorId);
  if (!settings) throw new AppointmentError("NOT_FOUND", "This doctor has no schedule settings.");
  return {
    settings,
    rules: state.rules.filter((rule) => rule.doctor_id === doctorId),
    exceptions: state.exceptions.filter((exception) => exception.doctor_id === doctorId),
    appointments: state.appointments.filter((appointment) => appointment.doctor_id === doctorId),
  };
}

function openSlots(state: MockState, doctor: Doctor, from: Date | string, to: Date | string, ignoreId?: string) {
  const schedule = scheduleFor(state, doctor.doctor_id);
  return generateSlots({
    ...schedule,
    appointments: schedule.appointments.filter((appointment) => appointment.appointment_id !== ignoreId),
    timeZone: doctor.timezone,
    displayTimeZone: browserTimeZone(),
    from,
    to,
    now: new Date(),
  });
}

function assertSlotOpen(state: MockState, doctor: Doctor, startsAt: string, ignoreId?: string) {
  const start = new Date(startsAt);
  if (Number.isNaN(start.getTime())) throw new AppointmentError("INVALID_INPUT", "Choose a valid time.");
  const days = openSlots(state, doctor, start, new Date(start.getTime() + 60_000), ignoreId);
  const slot = days.flatMap((day) => day.slots).find((item) => new Date(item.starts_at).getTime() === start.getTime());
  if (!slot) throw new AppointmentError("SLOT_TAKEN", "That time was just taken — here are the latest times.");
  return slot;
}

function ownAppointment(state: MockState, userId: string, appointmentId: string) {
  const appointment = state.appointments.find((item) => item.appointment_id === appointmentId && item.patient_id === userId);
  if (!appointment) throw new AppointmentError("NOT_FOUND", "We couldn't find that appointment.");
  if (appointment.status !== "scheduled") throw new AppointmentError("NOT_ALLOWED", "Only scheduled sessions can be changed.");
  return appointment;
}

function assertBeforeCutoff(state: MockState, appointment: Appointment, action: "cancel" | "reschedule") {
  const { settings } = scheduleFor(state, appointment.doctor_id);
  if (new Date(appointment.starts_at).getTime() - Date.now() < settings.cancel_cutoff_hours * HOUR) {
    throw new AppointmentError(
      "CANCEL_TOO_LATE",
      `Sessions can't be ${action === "cancel" ? "cancelled" : "rescheduled"} online within ${settings.cancel_cutoff_hours} hours of the start time. Please contact the clinic directly.`,
    );
  }
}

function withPatient(state: MockState, appointment: Appointment): ScheduleAppointment {
  const patient = state.patients.find((item) => item.patient_id === appointment.patient_id);
  return { ...appointment, patient_name: patient?.full_name ?? "Patient", risk_level: patient?.risk_level ?? null };
}

function replaceAppointment(state: MockState, next: Appointment): MockState {
  return {
    ...state,
    appointments: state.appointments.map((item) => (item.appointment_id === next.appointment_id ? next : item)),
  };
}

function validateTimes(start: string | null, end: string | null) {
  if (!start || !end || !TIME_PATTERN.test(start) || !TIME_PATTERN.test(end) || start >= end) {
    throw new AppointmentError("INVALID_INPUT", "Each time range needs a start time before its end time.");
  }
}

function validateException(input: ExceptionInput) {
  if (!DATE_PATTERN.test(input.date)) throw new AppointmentError("INVALID_INPUT", "Choose a valid date.");
  if (input.kind === "extra" || input.start_time || input.end_time) validateTimes(input.start_time, input.end_time);
}

function validateSettings({ settings, rules }: AvailabilitySettingsInput) {
  const inRange = (value: number, min: number, max: number) => Number.isInteger(value) && value >= min && value <= max;
  if (
    !inRange(settings.slot_minutes, 10, 120) ||
    !inRange(settings.buffer_minutes, 0, 60) ||
    !inRange(settings.min_notice_minutes, 0, 10_080) ||
    !inRange(settings.booking_window_days, 1, 365) ||
    !inRange(settings.cancel_cutoff_hours, 0, 168)
  ) {
    throw new AppointmentError("INVALID_INPUT", "One of the booking settings is outside its allowed range.");
  }
  rules.forEach((rule) => validateTimes(rule.start_time, rule.end_time));
}

// ---------- Patient ----------

export async function getMyDoctor(userId: string): Promise<MyDoctor> {
  if (!isMockAppointments) {
    // TODO: real API: GET /api/appointments/patients/{userId}/doctor
    return realApiPending();
  }
  return mock(() => {
    const state = getState();
    const doctor = doctorForPatient(state, userId);
    const { settings } = scheduleFor(state, doctor.doctor_id);
    return {
      doctor,
      policy: {
        slot_minutes: settings.slot_minutes,
        booking_window_days: settings.booking_window_days,
        cancel_cutoff_hours: settings.cancel_cutoff_hours,
        min_notice_minutes: settings.min_notice_minutes,
      },
    };
  });
}

export async function getAvailability(userId: string, from: string, to: string): Promise<Availability> {
  if (!isMockAppointments) {
    // TODO: real API: GET /api/appointments/patients/{userId}/availability?from=&to=&tz=
    return realApiPending();
  }
  return mock(() => {
    const state = getState();
    const doctor = doctorForPatient(state, userId);
    const { settings } = scheduleFor(state, doctor.doctor_id);
    const now = new Date();
    const windowEnd = new Date(now.getTime() + (settings.booking_window_days + 1) * 24 * HOUR);
    const days: AvailabilityDay[] = openSlots(state, doctor, from, to);
    const firstAvailable = openSlots(state, doctor, now, windowEnd)[0]?.slots[0] ?? null;
    return { days, first_available: firstAvailable };
  });
}

export async function bookAppointment(userId: string, input: BookingInput): Promise<Appointment> {
  if (!isMockAppointments) {
    // TODO: real API: POST /api/appointments (server re-checks the slot and returns 409 SLOT_TAKEN)
    return realApiPending();
  }
  return mock(() => {
    const state = getState();
    const doctor = doctorForPatient(state, userId);
    const reason = input.reason.trim();
    if (!reason) throw new AppointmentError("INVALID_INPUT", "Add a short reason for the visit.");
    if (!doctor.modes.includes(input.mode)) throw new AppointmentError("INVALID_INPUT", "This visit type isn't offered by your doctor.");
    const slot = assertSlotOpen(state, doctor, input.starts_at);

    const timestamp = nowIso();
    const appointment: Appointment = {
      appointment_id: createId("appt"),
      doctor_id: doctor.doctor_id,
      patient_id: userId,
      starts_at: slot.starts_at,
      ends_at: slot.ends_at,
      status: "scheduled",
      mode: input.mode,
      reason,
      patient_notes: input.patient_notes?.trim() || null,
      doctor_notes: null,
      cancel_reason: null,
      rescheduled_from: null,
      created_at: timestamp,
      updated_at: timestamp,
    };

    updateState((current) => {
      const name = input.patient_name?.trim();
      const known = current.patients.some((patient) => patient.patient_id === userId);
      const patients = known
        ? current.patients.map((patient) => (patient.patient_id === userId && name ? { ...patient, full_name: name } : patient))
        : [...current.patients, { patient_id: userId, full_name: name || "Patient", risk_level: null }];
      const assigned = current.assignments.some((item) => item.patient_id === userId);
      const assignments = assigned
        ? current.assignments
        : [...current.assignments, { patient_id: userId, doctor_id: doctor.doctor_id, assigned_at: timestamp }];
      return { ...current, patients, assignments, appointments: [...current.appointments, appointment] };
    });
    return appointment;
  });
}

export async function listMyAppointments(userId: string, scope: AppointmentScope): Promise<Appointment[]> {
  if (!isMockAppointments) {
    // TODO: real API: GET /api/appointments/patients/{userId}?scope=upcoming|past
    return realApiPending();
  }
  return mock(() => {
    const now = Date.now();
    const isUpcoming = (item: Appointment) => item.status === "scheduled" && new Date(item.ends_at).getTime() > now;
    const mine = getState().appointments.filter(
      (item) => item.patient_id === userId && (scope === "upcoming" ? isUpcoming(item) : !isUpcoming(item)),
    );
    const direction = scope === "upcoming" ? 1 : -1;
    return mine.sort((a, b) => direction * a.starts_at.localeCompare(b.starts_at));
  });
}

export async function cancelAppointment(userId: string, appointmentId: string, reason: string): Promise<Appointment> {
  if (!isMockAppointments) {
    // TODO: real API: POST /api/appointments/{appointmentId}/cancel
    return realApiPending();
  }
  return mock(() => {
    const state = getState();
    const appointment = ownAppointment(state, userId, appointmentId);
    assertBeforeCutoff(state, appointment, "cancel");
    const cancelled: Appointment = {
      ...appointment,
      status: "cancelled",
      cancel_reason: reason.trim() || null,
      updated_at: nowIso(),
    };
    updateState((current) => replaceAppointment(current, cancelled));
    return cancelled;
  });
}

export async function rescheduleAppointment(userId: string, appointmentId: string, startsAt: string): Promise<Appointment> {
  if (!isMockAppointments) {
    // TODO: real API: POST /api/appointments/{appointmentId}/reschedule
    return realApiPending();
  }
  return mock(() => {
    const state = getState();
    const original = ownAppointment(state, userId, appointmentId);
    assertBeforeCutoff(state, original, "reschedule");
    if (new Date(original.starts_at).getTime() === new Date(startsAt).getTime()) {
      throw new AppointmentError("INVALID_INPUT", "Choose a different time from your current booking.");
    }
    const doctor = state.doctors.find((item) => item.doctor_id === original.doctor_id) ?? doctorForPatient(state, userId);
    const slot = assertSlotOpen(state, doctor, startsAt, original.appointment_id);

    const timestamp = nowIso();
    const replacement: Appointment = {
      ...original,
      appointment_id: createId("appt"),
      starts_at: slot.starts_at,
      ends_at: slot.ends_at,
      doctor_notes: null,
      rescheduled_from: original.appointment_id,
      created_at: timestamp,
      updated_at: timestamp,
    };
    updateState((current) => {
      const cancelled = replaceAppointment(current, {
        ...original,
        status: "cancelled",
        cancel_reason: "Rescheduled",
        updated_at: timestamp,
      });
      return { ...cancelled, appointments: [...cancelled.appointments, replacement] };
    });
    return replacement;
  });
}

// ---------- Doctor ----------

export async function getDoctorProfile(doctorUserId: string): Promise<Doctor> {
  if (!isMockAppointments) {
    // TODO: real API: GET /api/appointments/doctors/{doctorUserId}
    return realApiPending();
  }
  return mock(() => doctorForUser(getState(), doctorUserId));
}

export async function getDoctorSchedule(doctorUserId: string, from: string, to: string): Promise<ScheduleAppointment[]> {
  if (!isMockAppointments) {
    // TODO: real API: GET /api/appointments/doctors/{doctorUserId}/schedule?from=&to=
    return realApiPending();
  }
  return mock(() => {
    const state = getState();
    const doctor = doctorForUser(state, doctorUserId);
    const fromMs = new Date(from).getTime();
    const toMs = new Date(to).getTime();
    return state.appointments
      .filter(
        (item) =>
          item.doctor_id === doctor.doctor_id &&
          new Date(item.starts_at).getTime() < toMs &&
          new Date(item.ends_at).getTime() > fromMs,
      )
      .sort((a, b) => a.starts_at.localeCompare(b.starts_at))
      .map((item) => withPatient(state, item));
  });
}

export async function listMyPatients(doctorUserId: string): Promise<DoctorPatient[]> {
  if (!isMockAppointments) {
    // TODO: real API: GET /api/appointments/doctors/{doctorUserId}/patients
    return realApiPending();
  }
  return mock(() => {
    const state = getState();
    const doctor = doctorForUser(state, doctorUserId);
    const now = Date.now();
    const appointments = state.appointments.filter((item) => item.doctor_id === doctor.doctor_id);
    const patientIds = new Set([
      ...state.assignments.filter((item) => item.doctor_id === doctor.doctor_id).map((item) => item.patient_id),
      ...appointments.map((item) => item.patient_id),
    ]);
    return state.patients
      .filter((patient) => patientIds.has(patient.patient_id))
      .map((patient) => {
        const theirs = appointments.filter((item) => item.patient_id === patient.patient_id);
        const next = theirs
          .filter((item) => item.status === "scheduled" && new Date(item.ends_at).getTime() > now)
          .sort((a, b) => a.starts_at.localeCompare(b.starts_at))[0];
        return {
          ...patient,
          next_appointment: next ?? null,
          past_session_count: theirs.filter((item) => item.status === "completed").length,
        };
      })
      .sort((a, b) => a.full_name.localeCompare(b.full_name));
  });
}

export async function updateAppointment(
  doctorUserId: string,
  appointmentId: string,
  update: AppointmentUpdate,
): Promise<ScheduleAppointment> {
  if (!isMockAppointments) {
    // TODO: real API: PATCH /api/appointments/{appointmentId}
    return realApiPending();
  }
  return mock(() => {
    const state = getState();
    const doctor = doctorForUser(state, doctorUserId);
    const appointment = state.appointments.find(
      (item) => item.appointment_id === appointmentId && item.doctor_id === doctor.doctor_id,
    );
    if (!appointment) throw new AppointmentError("NOT_FOUND", "We couldn't find that appointment.");
    if (update.status && appointment.status !== "scheduled") {
      throw new AppointmentError("NOT_ALLOWED", "Only scheduled sessions can change status.");
    }
    const next: Appointment = {
      ...appointment,
      status: update.status ?? appointment.status,
      cancel_reason: update.status === "cancelled" ? "Cancelled by clinic" : appointment.cancel_reason,
      doctor_notes: update.doctor_notes === undefined ? appointment.doctor_notes : update.doctor_notes.trim() || null,
      updated_at: nowIso(),
    };
    return withPatient(updateState((current) => replaceAppointment(current, next)), next);
  });
}

export async function getAvailabilitySettings(doctorUserId: string): Promise<AvailabilitySettings> {
  if (!isMockAppointments) {
    // TODO: real API: GET /api/appointments/doctors/{doctorUserId}/availability
    return realApiPending();
  }
  return mock(() => {
    const state = getState();
    const { settings, rules } = scheduleFor(state, doctorForUser(state, doctorUserId).doctor_id);
    return { settings, rules: [...rules].sort((a, b) => a.weekday - b.weekday || a.start_time.localeCompare(b.start_time)) };
  });
}

export async function saveAvailabilitySettings(
  doctorUserId: string,
  input: AvailabilitySettingsInput,
): Promise<AvailabilitySettings> {
  if (!isMockAppointments) {
    // TODO: real API: PUT /api/appointments/doctors/{doctorUserId}/availability
    return realApiPending();
  }
  return mock(() => {
    validateSettings(input);
    const doctorId = doctorForUser(getState(), doctorUserId).doctor_id;
    const settings = { ...input.settings, doctor_id: doctorId };
    const rules = input.rules.map((rule) => ({ ...rule, rule_id: createId("rule"), doctor_id: doctorId }));
    updateState((current) => ({
      ...current,
      settings: current.settings.map((item) => (item.doctor_id === doctorId ? settings : item)),
      rules: [...current.rules.filter((rule) => rule.doctor_id !== doctorId), ...rules],
    }));
    return { settings, rules };
  });
}

/** Future scheduled sessions that would fall outside working hours if `change` were saved. */
export async function previewAvailabilityChange(
  doctorUserId: string,
  change: AvailabilityChange,
): Promise<ScheduleAppointment[]> {
  if (!isMockAppointments) {
    // TODO: real API: POST /api/appointments/doctors/{doctorUserId}/availability/preview
    return realApiPending();
  }
  return mock(() => {
    const state = getState();
    const doctor = doctorForUser(state, doctorUserId);
    const current = scheduleFor(state, doctor.doctor_id);
    const rules = change.rules ?? current.rules;
    const exceptions = change.exceptions ?? current.exceptions;
    const now = Date.now();
    return current.appointments
      .filter((item) => item.status === "scheduled" && new Date(item.starts_at).getTime() > now)
      .filter((item) => !isWithinWorkingHours(item, rules, exceptions, doctor.timezone))
      .sort((a, b) => a.starts_at.localeCompare(b.starts_at))
      .map((item) => withPatient(state, item));
  });
}

export async function listExceptions(doctorUserId: string): Promise<AvailabilityException[]> {
  if (!isMockAppointments) {
    // TODO: real API: GET /api/appointments/doctors/{doctorUserId}/exceptions
    return realApiPending();
  }
  return mock(() => {
    const state = getState();
    return scheduleFor(state, doctorForUser(state, doctorUserId).doctor_id).exceptions.sort((a, b) =>
      `${a.date}${a.start_time ?? ""}`.localeCompare(`${b.date}${b.start_time ?? ""}`),
    );
  });
}

export async function addException(doctorUserId: string, input: ExceptionInput): Promise<AvailabilityException> {
  if (!isMockAppointments) {
    // TODO: real API: POST /api/appointments/doctors/{doctorUserId}/exceptions
    return realApiPending();
  }
  return mock(() => {
    validateException(input);
    const exception: AvailabilityException = {
      ...input,
      note: input.note?.trim() || null,
      exception_id: createId("exception"),
      doctor_id: doctorForUser(getState(), doctorUserId).doctor_id,
    };
    updateState((current) => ({ ...current, exceptions: [...current.exceptions, exception] }));
    return exception;
  });
}

export async function removeException(doctorUserId: string, exceptionId: string): Promise<void> {
  if (!isMockAppointments) {
    // TODO: real API: DELETE /api/appointments/doctors/{doctorUserId}/exceptions/{exceptionId}
    return realApiPending();
  }
  return mock(() => {
    const doctorId = doctorForUser(getState(), doctorUserId).doctor_id;
    updateState((current) => ({
      ...current,
      exceptions: current.exceptions.filter(
        (item) => !(item.exception_id === exceptionId && item.doctor_id === doctorId),
      ),
    }));
  });
}

// ---------- Demo ----------

export async function resetDemoData(): Promise<void> {
  if (!isMockAppointments) throw new AppointmentError("NOT_ALLOWED", "Demo data can only be reset in mock mode.");
  return mock(() => {
    resetMockData();
  });
}
