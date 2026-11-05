export type AppointmentStatus = "scheduled" | "completed" | "cancelled" | "no_show";
export type AppointmentMode = "in_person" | "video";
export type RiskLevel = "low" | "moderate" | "high";

/** 0 = Sunday … 6 = Saturday, matching Date#getDay. */
export type Weekday = 0 | 1 | 2 | 3 | 4 | 5 | 6;

export type Doctor = {
  doctor_id: string;
  full_name: string;
  specialty: string;
  clinic_name: string;
  clinic_address: string;
  modes: AppointmentMode[];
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
  mode: AppointmentMode;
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

export type MyDoctor = {
  doctor: Doctor;
  policy: BookingPolicy;
};

export type Availability = {
  days: AvailabilityDay[];
  first_available: Slot | null;
};

export type BookingInput = {
  starts_at: string;
  mode: AppointmentMode;
  reason: string;
  patient_notes?: string;
  /** Mock mode only: the real API will take the name from the signed-in profile. */
  patient_name?: string;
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

export type DoctorPatient = Patient & {
  next_appointment: Appointment | null;
  past_session_count: number;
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

/** Proposed availability, used to warn about booked sessions a change would leave outside working hours. */
export type AvailabilityChange = {
  rules?: AvailabilityRuleInput[];
  exceptions?: ExceptionInput[];
};
