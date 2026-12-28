import { API_BASE_URL } from "../../pages/domain-expert/constants";
import { sessionHeaders } from "../supabase";
import { AppointmentError, type AppointmentErrorCode } from "./errors";
import type { MockState } from "./mockData";
import { createId, getState, updateState } from "./mockStore";
import { generateSlots, isWithinWorkingHours } from "./slots";
import type {
  Appointment,
  AppointmentScope,
  AppointmentUpdate,
  Availability,
  AvailabilityChange,
  AvailabilityDay,
  AvailabilityException,
  AvailabilityRuleInput,
  AvailabilitySettings,
  AvailabilitySettingsInput,
  BookingInput,
  BookingResult,
  Doctor,
  DoctorProfile,
  DoctorProfileInput,
  DoctorScheduleBundle,
  ExceptionInput,
  MyDoctor,
  ScheduleAppointment,
} from "./types";

// The only module the UI imports for appointments. Each function calls server-api (`/api/appointments`), or the
// in-browser demo data when VITE_USE_MOCK_APPOINTMENTS=true. The signed-in account comes from the bearer token;
// the `userId` / `doctorUserId` arguments are used only by the demo data.

export type * from "./types";
export { AppointmentError, errorMessage, isAppointmentError } from "./errors";
/** Pure helper (no data access) used to shade working hours in the doctor's calendar. */
export { getWorkingRanges } from "./slots";

export const isMockAppointments = (import.meta.env?.VITE_USE_MOCK_APPOINTMENTS ?? "false") === "true";

const MOCK_DELAY_MS = 300;
const HOUR = 3_600_000;
const TIME_PATTERN = /^([01]\d|2[0-3]):[0-5]\d$/;
const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

const browserTimeZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;
const nowIso = () => new Date().toISOString();

// ---------- server-api ----------

const ERROR_CODES: readonly AppointmentErrorCode[] = [
  "SLOT_TAKEN",
  "CANCEL_TOO_LATE",
  "NOT_FOUND",
  "NOT_ALLOWED",
  "INVALID_INPUT",
];
/** Used when a response has no recognised `code` (e.g. a proxy error page). */
const STATUS_CODES: Record<number, AppointmentErrorCode> = {
  403: "NOT_ALLOWED",
  404: "NOT_FOUND",
  409: "SLOT_TAKEN",
  422: "INVALID_INPUT",
};

type Envelope = { success?: boolean; code?: string; message?: string; detail?: unknown };

async function api<T>(path: string, init: { method?: string; query?: Record<string, string>; body?: unknown } = {}): Promise<T> {
  const query = init.query ? `?${new URLSearchParams(init.query).toString()}` : "";
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/appointments${path}${query}`, {
      method: init.method ?? "GET",
      headers: { "Content-Type": "application/json", ...(await sessionHeaders()) },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
  } catch {
    throw new AppointmentError("UNAVAILABLE", "We couldn't reach the appointments service. Check your connection and try again.");
  }

  const body = (await response.json().catch(() => null)) as (T & Envelope) | null;
  if (response.ok && body) return body;
  if (response.status === 401) {
    throw new AppointmentError("UNAUTHENTICATED", "Your session has expired. Please sign in again.");
  }
  const code = ERROR_CODES.find((item) => item === body?.code) ?? STATUS_CODES[response.status] ?? "UNAVAILABLE";
  const message =
    body?.message ??
    (typeof body?.detail === "string" ? body.detail : null) ??
    "Something went wrong with the appointments service. Please try again.";
  throw new AppointmentError(code, message);
}

// server-api rejects unknown fields, so request bodies are built field by field.
const ruleBody = ({ weekday, start_time, end_time }: AvailabilityRuleInput) => ({ weekday, start_time, end_time });
const exceptionBody = ({ date, kind, start_time, end_time, note }: ExceptionInput) => ({ date, kind, start_time, end_time, note });

// ---------- Mock helpers ----------

async function mock<T>(run: () => T): Promise<T> {
  await new Promise((resolve) => setTimeout(resolve, MOCK_DELAY_MS));
  return structuredClone(run());
}

function assignedDoctor(state: MockState, userId: string): Doctor | undefined {
  const assignment = state.assignments.find((item) => item.patient_id === userId);
  return state.doctors.find((doctor) => doctor.doctor_id === assignment?.doctor_id);
}

/** The patient's doctor, or the one they chose if they have none yet. */
function doctorForPatient(state: MockState, userId: string, chosenId?: string): Doctor {
  const doctor = assignedDoctor(state, userId) ?? state.doctors.find((item) => item.doctor_id === chosenId);
  if (!doctor) throw new AppointmentError("INVALID_INPUT", "Choose a clinician first.");
  return doctor;
}

function withPolicy(state: MockState, doctor: Doctor): MyDoctor {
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

function mockSchedule(state: MockState, doctorUserId: string, from: string, to: string): DoctorScheduleBundle {
  const doctor = doctorForUser(state, doctorUserId);
  const { settings, rules, exceptions } = scheduleFor(state, doctor.doctor_id);
  const fromMs = new Date(from).getTime();
  const toMs = new Date(to).getTime();
  return {
    // Demo doctors always take new patients.
    doctor: { ...doctor, accepting_new_patients: true },
    availability: {
      settings,
      rules: [...rules].sort((a, b) => a.weekday - b.weekday || a.start_time.localeCompare(b.start_time)),
    },
    exceptions: [...exceptions].sort((a, b) =>
      `${a.date}${a.start_time ?? ""}`.localeCompare(`${b.date}${b.start_time ?? ""}`),
    ),
    appointments: state.appointments
      .filter(
        (item) =>
          item.doctor_id === doctor.doctor_id &&
          new Date(item.starts_at).getTime() < toMs &&
          new Date(item.ends_at).getTime() > fromMs,
      )
      .sort((a, b) => a.starts_at.localeCompare(b.starts_at))
      .map((item) => withPatient(state, item)),
  };
}

// ---------- Patient ----------

/** The patient's doctor, or null until they have chosen one. */
export async function getMyDoctor(userId: string): Promise<MyDoctor | null> {
  if (!isMockAppointments) {
    const { doctor, policy } = await api<MyDoctor | { doctor: null; policy: null }>("/me/doctor");
    return doctor ? { doctor, policy } : null;
  }
  return mock(() => {
    const state = getState();
    const doctor = assignedDoctor(state, userId);
    return doctor ? withPolicy(state, doctor) : null;
  });
}

/** Clinicians accepting new patients, for a patient who has no doctor yet. */
export async function listCliniciansToChoose(userId: string): Promise<MyDoctor[]> {
  if (!isMockAppointments) return (await api<{ items: MyDoctor[] }>("/me/doctors")).items;
  return mock(() => {
    const state = getState();
    return state.doctors.filter((doctor) => doctor.doctor_id !== userId).map((doctor) => withPolicy(state, doctor));
  });
}

/**
 * Open slots in [from, to), grouped by date in the browser's timezone, plus the first bookable slot. A patient
 * without a doctor passes the clinician they are considering.
 */
export async function getAvailability(userId: string, from: string, to: string, doctorId?: string): Promise<Availability> {
  if (!isMockAppointments) {
    const { days, first_available } = await api<Availability>("/me/availability", {
      query: { from, to, tz: browserTimeZone(), ...(doctorId ? { doctor_id: doctorId } : {}) },
    });
    return { days, first_available };
  }
  return mock(() => {
    const state = getState();
    const doctor = doctorForPatient(state, userId, doctorId);
    const { settings } = scheduleFor(state, doctor.doctor_id);
    const now = new Date();
    const windowEnd = new Date(now.getTime() + (settings.booking_window_days + 1) * 24 * HOUR);
    const days: AvailabilityDay[] = openSlots(state, doctor, from, to);
    const firstAvailable = openSlots(state, doctor, now, windowEnd)[0]?.slots[0] ?? null;
    return { days, first_available: firstAvailable };
  });
}

/**
 * Books a slot. server-api re-checks it (SLOT_TAKEN if it has gone), saves the chosen clinician as the
 * patient's doctor on their first booking and creates the chosen reminders in the same transaction. Demo mode creates no reminders.
 */
export async function bookAppointment(userId: string, input: BookingInput): Promise<BookingResult> {
  if (!isMockAppointments) {
    const { appointment, reminders } = await api<BookingResult>("", {
      method: "POST",
      body: {
        doctor_id: input.doctor_id,
        starts_at: input.starts_at,
        reason: input.reason,
        patient_notes: input.patient_notes || null,
        reminder_offsets: input.reminder_offsets ?? [],
        email: input.email ?? false,
        timezone: browserTimeZone(),
      },
    });
    return { appointment, reminders };
  }
  return mock(() => {
    const state = getState();
    const doctor = doctorForPatient(state, userId, input.doctor_id);
    const reason = input.reason.trim();
    if (!reason) throw new AppointmentError("INVALID_INPUT", "Add a short reason for the visit.");
    const slot = assertSlotOpen(state, doctor, input.starts_at);

    const timestamp = nowIso();
    const appointment: Appointment = {
      appointment_id: createId("appt"),
      doctor_id: doctor.doctor_id,
      patient_id: userId,
      starts_at: slot.starts_at,
      ends_at: slot.ends_at,
      status: "scheduled",
      reason,
      patient_notes: input.patient_notes?.trim() || null,
      doctor_notes: null,
      cancel_reason: null,
      rescheduled_from: null,
      created_at: timestamp,
      updated_at: timestamp,
    };

    updateState((current) => {
      const known = current.patients.some((patient) => patient.patient_id === userId);
      const patients = known ? current.patients : [...current.patients, { patient_id: userId, full_name: "Patient", risk_level: null }];
      const assigned = current.assignments.some((item) => item.patient_id === userId);
      const assignments = assigned
        ? current.assignments
        : [...current.assignments, { patient_id: userId, doctor_id: doctor.doctor_id, assigned_at: timestamp }];
      return { ...current, patients, assignments, appointments: [...current.appointments, appointment] };
    });
    return { appointment, reminders: [] };
  });
}

export async function listMyAppointments(userId: string, scope: AppointmentScope): Promise<Appointment[]> {
  if (!isMockAppointments) {
    return (await api<{ items: Appointment[] }>("/me/appointments", { query: { scope } })).items;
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

/** Cancels the patient's own appointment; server-api removes its reminders in the same transaction. */
export async function cancelAppointment(userId: string, appointmentId: string, reason: string): Promise<Appointment> {
  if (!isMockAppointments) {
    const path = `/${encodeURIComponent(appointmentId)}/cancel`;
    return (await api<{ appointment: Appointment }>(path, { method: "POST", body: { reason } })).appointment;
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

/**
 * Moves an appointment to a new slot: the old one is cancelled ("Rescheduled") and a new one links back to it.
 * server-api moves the reminders with the same lead time and drops any that would now be in the past;
 * `reminders` lists the ones that moved.
 */
export async function rescheduleAppointment(userId: string, appointmentId: string, startsAt: string): Promise<BookingResult> {
  if (!isMockAppointments) {
    const path = `/${encodeURIComponent(appointmentId)}/reschedule`;
    const { appointment, reminders } = await api<BookingResult>(path, {
      method: "POST",
      body: { starts_at: startsAt, timezone: browserTimeZone() },
    });
    return { appointment, reminders };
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
    return { appointment: replacement, reminders: [] };
  });
}

// ---------- Doctor ----------

/**
 * Everything the Schedule page needs in one request: profile, booking rules, weekly hours, time off and the
 * appointments overlapping [from, to) with patient names and risk levels. A clinician's first call sets up a
 * default profile and hours.
 */
export async function getDoctorScheduleBundle(doctorUserId: string, from: string, to: string): Promise<DoctorScheduleBundle> {
  if (!isMockAppointments) {
    const { doctor, availability, exceptions, appointments } = await api<DoctorScheduleBundle>("/doctor/schedule", {
      query: { from, to },
    });
    return { doctor, availability, exceptions, appointments };
  }
  return mock(() => mockSchedule(getState(), doctorUserId, from, to));
}

/** The parts of the schedule bundle, for callers that need only one. Each makes a schedule request. */
export async function getDoctorProfile(doctorUserId: string): Promise<DoctorProfile> {
  const now = nowIso();
  return (await getDoctorScheduleBundle(doctorUserId, now, new Date(Date.now() + 60_000).toISOString())).doctor;
}

export async function getDoctorSchedule(doctorUserId: string, from: string, to: string): Promise<ScheduleAppointment[]> {
  return (await getDoctorScheduleBundle(doctorUserId, from, to)).appointments;
}

export async function getAvailabilitySettings(doctorUserId: string): Promise<AvailabilitySettings> {
  const now = nowIso();
  return (await getDoctorScheduleBundle(doctorUserId, now, new Date(Date.now() + 60_000).toISOString())).availability;
}

export async function listExceptions(doctorUserId: string): Promise<AvailabilityException[]> {
  const now = nowIso();
  return (await getDoctorScheduleBundle(doctorUserId, now, new Date(Date.now() + 60_000).toISOString())).exceptions;
}

/** Marks a session completed, no-show or cancelled ("Cancelled by clinic") and/or edits notes. Reminders go on a status change. */
export async function updateAppointment(
  doctorUserId: string,
  appointmentId: string,
  update: AppointmentUpdate,
): Promise<ScheduleAppointment> {
  if (!isMockAppointments) {
    const body: AppointmentUpdate = {};
    if (update.status !== undefined) body.status = update.status;
    if (update.doctor_notes !== undefined) body.doctor_notes = update.doctor_notes;
    const path = `/${encodeURIComponent(appointmentId)}`;
    return (await api<{ appointment: ScheduleAppointment }>(path, { method: "PATCH", body })).appointment;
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

/** Clinic details patients see, the doctor's timezone, and whether new patients are assigned to them. */
export async function updateDoctorProfile(doctorUserId: string, input: DoctorProfileInput): Promise<DoctorProfile> {
  if (!isMockAppointments) {
    const { specialty, clinic_name, clinic_address, timezone, accepting_new_patients } = input;
    const body = { specialty, clinic_name, clinic_address, timezone, accepting_new_patients };
    return (await api<{ doctor: DoctorProfile }>("/doctor/profile", { method: "PUT", body })).doctor;
  }
  return mock(() => {
    const doctor = doctorForUser(getState(), doctorUserId);
    const { accepting_new_patients, ...details } = input;
    const next: Doctor = { ...doctor, ...details };
    updateState((current) => ({
      ...current,
      doctors: current.doctors.map((item) => (item.doctor_id === doctor.doctor_id ? next : item)),
    }));
    return { ...next, accepting_new_patients };
  });
}

/** Replaces the booking rules and every weekly working range. */
export async function saveAvailabilitySettings(
  doctorUserId: string,
  input: AvailabilitySettingsInput,
): Promise<AvailabilitySettings> {
  if (!isMockAppointments) {
    const { slot_minutes, buffer_minutes, min_notice_minutes, booking_window_days, cancel_cutoff_hours } = input.settings;
    const body = {
      settings: { slot_minutes, buffer_minutes, min_notice_minutes, booking_window_days, cancel_cutoff_hours },
      rules: input.rules.map(ruleBody),
    };
    const { settings, rules } = await api<AvailabilitySettings>("/doctor/availability", { method: "PUT", body });
    return { settings, rules };
  }
  return mock(() => {
    validateSettings(input);
    const doctorId = doctorForUser(getState(), doctorUserId).doctor_id;
    const settings = { ...input.settings, doctor_id: doctorId };
    const rules = input.rules.map((rule) => ({ ...ruleBody(rule), rule_id: createId("rule"), doctor_id: doctorId }));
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
    const body = {
      ...(change.rules ? { rules: change.rules.map(ruleBody) } : {}),
      ...(change.exceptions ? { exceptions: change.exceptions.map(exceptionBody) } : {}),
    };
    return (await api<{ items: ScheduleAppointment[] }>("/doctor/availability/preview", { method: "POST", body })).items;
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

export async function addException(doctorUserId: string, input: ExceptionInput): Promise<AvailabilityException> {
  if (!isMockAppointments) {
    const body = exceptionBody(input);
    return (await api<{ exception: AvailabilityException }>("/doctor/exceptions", { method: "POST", body })).exception;
  }
  return mock(() => {
    validateException(input);
    const exception: AvailabilityException = {
      ...exceptionBody(input),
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
    await api<{ success: boolean }>(`/doctor/exceptions/${encodeURIComponent(exceptionId)}`, { method: "DELETE" });
    return;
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
