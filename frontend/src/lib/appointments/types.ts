export type AppointmentStatus = "scheduled" | "completed" | "cancelled" | "no_show";
export type RiskLevel = "low" | "moderate" | "high";

/** 0 = Sunday … 6 = Saturday, matching Date#getDay. */
export type Weekday = 0 | 1 | 2 | 3 | 4 | 5 | 6;

export type Doctor = {
  doctor_id: string;
  full_name: string;
  specialty: string;
  clinic_name: string;
  clinic_address: string;
  timezone: string;
};

export type Patient = {
  patient_id: string;
  full_name: string;
  risk_level: RiskLevel | null;
};

export type Assignment = {
  patient_id: string;
  doctor_id: string;
  assigned_at: string;
};

export type ScheduleSettings = {
  doctor_id: string;
  slot_minutes: number;
  buffer_minutes: number;
  min_notice_minutes: number;
  booking_window_days: number;
  cancel_cutoff_hours: number;
};

/** A recurring weekly working range, in the doctor's timezone ("HH:mm"). */
export type AvailabilityRule = {
  rule_id: string;
  doctor_id: string;
  weekday: Weekday;
  start_time: string;
  end_time: string;
};

/**
 * A one-off change on a date in the doctor's timezone.
 * "unavailable" with no times blocks the whole day; "extra" always has times.
 */
export type AvailabilityException = {
  exception_id: string;
  doctor_id: string;
  date: string;
  kind: "unavailable" | "extra";
  start_time: string | null;
  end_time: string | null;
  note: string | null;
};

export type Appointment = {
  appointment_id: string;
  doctor_id: string;
  patient_id: string;
  starts_at: string;
  ends_at: string;
  status: AppointmentStatus;
  reason: string;
  patient_notes: string | null;
  doctor_notes: string | null;
  cancel_reason: string | null;
  rescheduled_from: string | null;
  created_at: string;
  updated_at: string;
};

export type Slot = {
  starts_at: string;
  ends_at: string;
};

export type AvailabilityDay = {
  /** Calendar date ("yyyy-MM-dd") in the timezone the slots were grouped by. */
  date: string;
  slots: Slot[];
};

export type BookingPolicy = Pick<
  ScheduleSettings,
  "slot_minutes" | "booking_window_days" | "cancel_cutoff_hours" | "min_notice_minutes"
>;

/** A clinician with their booking rules: the patient's own doctor, or one they can choose. */
export type MyDoctor = {
  doctor: Doctor;
  policy: BookingPolicy;
};

export type Availability = {
  days: AvailabilityDay[];
  first_available: Slot | null;
};

export type ReminderOffset = "day" | "hour";

export type BookingInput = {
  /** The clinician being booked. For a first booking this is the patient's choice, and it is permanent. */
  doctor_id: string;
  starts_at: string;
  reason: string;
  patient_notes?: string;
  /** Reminders server-api creates with the booking: 1 day and/or 1 hour before. Offsets already past are skipped. */
  reminder_offsets?: ReminderOffset[];
  /** Also send the reminders by email. */
  email?: boolean;
};

/** A reminder server-api created or moved together with an appointment. */
export type AppointmentReminder = {
  /** null when a moved reminder's lead time matches neither offset. */
  offset: ReminderOffset | null;
  label: string;
  reminder_id: string;
  reminder_time: string;
};

/** Booking or rescheduling result: the appointment and the reminders now linked to it. */
export type BookingResult = {
  appointment: Appointment;
  reminders: AppointmentReminder[];
};

export type AppointmentScope = "upcoming" | "past";

export type ScheduleAppointment = Appointment & {
  patient_name: string;
  risk_level: RiskLevel | null;
};

export type AppointmentUpdate = {
  status?: Exclude<AppointmentStatus, "scheduled">;
  doctor_notes?: string;
};

export type AvailabilitySettings = {
  settings: ScheduleSettings;
  rules: AvailabilityRule[];
};

export type AvailabilityRuleInput = Pick<AvailabilityRule, "weekday" | "start_time" | "end_time">;

export type AvailabilitySettingsInput = {
  settings: Omit<ScheduleSettings, "doctor_id">;
  rules: AvailabilityRuleInput[];
};

export type ExceptionInput = Pick<
  AvailabilityException,
  "date" | "kind" | "start_time" | "end_time" | "note"
>;

/** The doctor's own view of their profile: what patients see plus whether new patients are assigned to them. */
export type DoctorProfile = Doctor & {
  accepting_new_patients: boolean;
};

export type DoctorProfileInput = Omit<DoctorProfile, "doctor_id" | "full_name">;

/** Everything the doctor's Schedule page loads in one request. */
export type DoctorScheduleBundle = {
  doctor: DoctorProfile;
  availability: AvailabilitySettings;
  exceptions: AvailabilityException[];
  appointments: ScheduleAppointment[];
};

/** Proposed availability, used to warn about booked sessions a change would leave outside working hours. */
export type AvailabilityChange = {
  rules?: AvailabilityRuleInput[];
  exceptions?: ExceptionInput[];
};
