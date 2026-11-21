import { addDays, format, parseISO, subDays } from "date-fns";
import { formatInTimeZone, fromZonedTime } from "date-fns-tz";
import type {
  Appointment,
  AppointmentStatus,
  Assignment,
  AvailabilityException,
  AvailabilityRule,
  Doctor,
  Patient,
  ScheduleSettings,
  Weekday,
} from "./types";

// Fictional demo records only. Every date is computed relative to `now` so the demo never goes stale.

export type MockState = {
  version: 1;
  seeded_on: string;
  doctors: Doctor[];
  patients: Patient[];
  assignments: Assignment[];
  settings: ScheduleSettings[];
  rules: AvailabilityRule[];
  exceptions: AvailabilityException[];
  appointments: Appointment[];
};

const TIMEZONE = "Asia/Kuala_Lumpur";
const DOCTOR_PRIMARY = "demo-doctor-001";
const DOCTOR_SECONDARY = "demo-doctor-002";

const doctors: Doctor[] = [
  {
    doctor_id: DOCTOR_PRIMARY,
    full_name: "Dr. Jane Smith",
    specialty: "Cardiologist",
    clinic_name: "Universiti Malaya Medical Centre",
    clinic_address: "Jalan Profesor Diraja Ungku Aziz, Lembah Pantai, 59100 Kuala Lumpur",
    timezone: TIMEZONE,
  },
  {
    doctor_id: DOCTOR_SECONDARY,
    full_name: "Dr. Demo Physician",
    specialty: "Preventive Cardiology",
    clinic_name: "CardioXAI Demo Wellness Centre",
    clinic_address: "Unit 5-2, 8 Jalan Sampel, 47800 Petaling Jaya",
    timezone: TIMEZONE,
  },
];

const patients: Patient[] = [
  { patient_id: "demo-patient-001", full_name: "John Doe", risk_level: "high" },
  { patient_id: "demo-patient-002", full_name: "Jane Smith", risk_level: "moderate" },
  { patient_id: "demo-patient-003", full_name: "Michael Brown", risk_level: "low" },
  { patient_id: "demo-patient-004", full_name: "Emily Davis", risk_level: "moderate" },
  { patient_id: "demo-patient-005", full_name: "Ahmad Rahman", risk_level: "high" },
  { patient_id: "demo-patient-006", full_name: "Siti Aminah", risk_level: "low" },
  { patient_id: "demo-patient-007", full_name: "Wei Jie Lim", risk_level: "moderate" },
  { patient_id: "demo-patient-008", full_name: "Priya Raj", risk_level: "low" },
  { patient_id: "demo-patient-009", full_name: "David Wilson", risk_level: "high" },
  { patient_id: "demo-patient-010", full_name: "Sarah Johnson", risk_level: "moderate" },
  { patient_id: "demo-patient-011", full_name: "Hafiz Ismail", risk_level: "low" },
  { patient_id: "demo-patient-012", full_name: "Mei Chen", risk_level: "moderate" },
  { patient_id: "demo-patient-013", full_name: "Ravi Kumar", risk_level: "high" },
  { patient_id: "demo-patient-014", full_name: "Olivia Martin", risk_level: "low" },
  { patient_id: "demo-patient-015", full_name: "Daniel Lee", risk_level: "moderate" },
  { patient_id: "demo-patient-016", full_name: "Nurul Huda", risk_level: "low" },
];

/** Patients assigned to the primary demo doctor; the rest belong to the secondary demo doctor. */
const PRIMARY_DOCTOR_PATIENTS = patients.slice(0, 14).map((patient) => patient.patient_id);

const WEEKDAYS: Weekday[] = [1, 2, 3, 4, 5];

function weeklyRules(doctorId: string, weekday: [string, string][], saturday: [string, string]): AvailabilityRule[] {
  const ranges = [
    ...WEEKDAYS.flatMap((day) => weekday.map(([start, end]) => ({ day, start, end }))),
    { day: 6 as Weekday, start: saturday[0], end: saturday[1] },
  ];
  return ranges.map(({ day, start, end }, index) => ({
    rule_id: `${doctorId}-rule-${index + 1}`,
    doctor_id: doctorId,
    weekday: day,
    start_time: start,
    end_time: end,
  }));
}

function settingsFor(doctorId: string): ScheduleSettings {
  return {
    doctor_id: doctorId,
    slot_minutes: 30,
    buffer_minutes: 0,
    min_notice_minutes: 120,
    booking_window_days: 60,
    cancel_cutoff_hours: 24,
  };
}

const shiftDate = (dateKey: string, days: number) => format(addDays(parseISO(dateKey), days), "yyyy-MM-dd");
const weekdayOf = (dateKey: string) => parseISO(dateKey).getDay();
const at = (dateKey: string, time: string) => fromZonedTime(`${dateKey}T${time}:00`, TIMEZONE).toISOString();

/** The `offset`-th weekday (Mon–Fri) after (positive) or before (negative) `today`, skipping `skip` dates. */
function businessDay(today: string, offset: number, skip: Set<string> = new Set()) {
  const step = offset > 0 ? 1 : -1;
  let date = today;
  let remaining = Math.abs(offset);
  while (remaining > 0) {
    date = shiftDate(date, step);
    const weekday = weekdayOf(date);
    if (weekday !== 0 && weekday !== 6 && !skip.has(date)) remaining -= 1;
  }
  return date;
}

type SeedAppointment = {
  doctor: string;
  patient: string;
  day: string;
  time: string;
  status: AppointmentStatus;
  reason: string;
  doctor_notes?: string;
  cancel_reason?: string;
};

const REASONS = [
  "Follow-up on risk assessment",
  "Blood pressure review",
  "Cholesterol results discussion",
  "Discuss action plan progress",
  "Annual heart check",
  "Exercise plan check-in",
  "Diet and lifestyle review",
  "General consultation",
];

// Start times per weekday pattern, inside the primary demo doctor's 09:00-12:00 and 14:00-17:00 hours, leaving free slots to book.
const WEEKDAY_TIMES = [
  ["09:00", "10:30", "14:00", "15:30"],
  ["09:30", "11:00", "14:30", "16:00"],
  ["10:00", "11:30", "15:00"],
  ["09:00", "10:00", "14:30", "16:30"],
  ["09:30", "11:30", "14:00", "15:00"],
];
const EVENING_TIMES = ["17:30", "18:30"];
const SCHEDULE_DAYS_BEFORE = 10;
const SCHEDULE_DAYS_AFTER = 12;

/** A busy, deterministic schedule for the primary demo doctor around `today`: past sessions completed, future ones scheduled. */
function tanSchedule(now: Date, today: string, dayOff: string, eveningClinic: string): SeedAppointment[] {
  const seeds: SeedAppointment[] = [];
  for (let offset = -SCHEDULE_DAYS_BEFORE; offset <= SCHEDULE_DAYS_AFTER; offset += 1) {
    const day = shiftDate(today, offset);
    const weekday = weekdayOf(day);
    // Weekdays only: no sessions on Saturday or Sunday.
    if (weekday === 0 || weekday === 6 || day === dayOff) continue;
    const times = [...WEEKDAY_TIMES[(offset + SCHEDULE_DAYS_BEFORE) % WEEKDAY_TIMES.length], ...(day === eveningClinic ? EVENING_TIMES : [])];

    times.forEach((time, slot) => {
      const n = seeds.length;
      const isPast = new Date(at(day, time)).getTime() < now.getTime();
      const status: AppointmentStatus = isPast ? (n % 9 === 4 ? "no_show" : "completed") : n % 11 === 7 ? "cancelled" : "scheduled";
      seeds.push({
        doctor: DOCTOR_PRIMARY,
        patient: PRIMARY_DOCTOR_PATIENTS[(n * 5) % PRIMARY_DOCTOR_PATIENTS.length], // 5 is coprime with 14, so every patient comes round evenly
        day,
        time,
        status,
        reason: REASONS[n % REASONS.length],
        doctor_notes: status === "completed" && n % 4 === 0 ? "Reviewed progress. Continue the current plan and home monitoring." : undefined,
        cancel_reason: status === "cancelled" ? "Patient unable to attend" : undefined,
      });
    });
  }
  return seeds;
}

export function createSeedData(now: Date): MockState {
  const today = formatInTimeZone(now, TIMEZONE, "yyyy-MM-dd");
  const nextMonday = shiftDate(today, (8 - weekdayOf(today)) % 7 || 7);
  const dayOff = shiftDate(nextMonday, 2);
  const eveningClinic = shiftDate(nextMonday, 3);
  const createdAt = subDays(now, 14).toISOString();

  const seeds: SeedAppointment[] = [
    ...tanSchedule(now, today, dayOff, eveningClinic),
    { doctor: DOCTOR_SECONDARY, patient: "demo-patient-016", day: businessDay(today, -2), time: "14:30", status: "completed", reason: "Lifestyle consultation" },
    { doctor: DOCTOR_SECONDARY, patient: "demo-patient-015", day: businessDay(today, 2), time: "09:00", status: "scheduled", reason: "Chest discomfort follow-up" },
  ];

  const appointments: Appointment[] = seeds.map((seed, index) => ({
    appointment_id: `demo-appt-${String(index + 1).padStart(3, "0")}`,
    doctor_id: seed.doctor,
    patient_id: seed.patient,
    starts_at: at(seed.day, seed.time),
    ends_at: new Date(new Date(at(seed.day, seed.time)).getTime() + 30 * 60_000).toISOString(),
    status: seed.status,
    reason: seed.reason,
    patient_notes: null,
    doctor_notes: seed.doctor_notes ?? null,
    cancel_reason: seed.cancel_reason ?? null,
    rescheduled_from: null,
    created_at: createdAt,
    updated_at: createdAt,
  }));

  return {
    version: 1,
    seeded_on: today,
    doctors,
    patients,
    assignments: patients.map((patient, index) => ({
      patient_id: patient.patient_id,
      doctor_id: index < PRIMARY_DOCTOR_PATIENTS.length ? DOCTOR_PRIMARY : DOCTOR_SECONDARY,
      assigned_at: createdAt,
    })),
    settings: [settingsFor(DOCTOR_PRIMARY), settingsFor(DOCTOR_SECONDARY)],
    rules: [
      ...weeklyRules(DOCTOR_PRIMARY, [["09:00", "12:00"], ["14:00", "17:00"]], ["09:00", "12:00"]),
      ...weeklyRules(DOCTOR_SECONDARY, [["08:30", "12:30"], ["14:00", "16:30"]], ["09:30", "12:30"]),
    ],
    exceptions: [
      { exception_id: "demo-exception-001", doctor_id: DOCTOR_PRIMARY, date: dayOff, kind: "unavailable", start_time: null, end_time: null, note: "Conference day" },
      { exception_id: "demo-exception-002", doctor_id: DOCTOR_PRIMARY, date: eveningClinic, kind: "extra", start_time: "17:00", end_time: "20:00", note: "Evening clinic" },
    ],
    appointments,
  };
}
