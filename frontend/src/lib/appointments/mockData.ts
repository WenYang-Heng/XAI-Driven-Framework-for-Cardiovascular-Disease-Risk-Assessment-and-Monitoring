import { addDays, format, parseISO, subDays } from "date-fns";
import { formatInTimeZone, fromZonedTime } from "date-fns-tz";
import type {
  Appointment,
  AppointmentMode,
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
const DR_TAN = "demo-doctor-001";
const DR_NAIR = "demo-doctor-002";

const doctors: Doctor[] = [
  {
    doctor_id: DR_TAN,
    full_name: "Dr. Mei Ling Tan",
    specialty: "Cardiologist",
    clinic_name: "Universiti Malaya Medical Centre",
    clinic_address: "Jalan Profesor Diraja Ungku Aziz, Lembah Pantai, 59100 Kuala Lumpur",
    modes: ["in_person", "video"],
    timezone: TIMEZONE,
  },
  {
    doctor_id: DR_NAIR,
    full_name: "Dr. Arjun Nair",
    specialty: "Preventive Cardiology",
    clinic_name: "CardioXAI Demo Wellness Centre",
    clinic_address: "Unit 5-2, 8 Jalan Sampel, 47800 Petaling Jaya",
    modes: ["in_person"],
    timezone: TIMEZONE,
  },
];

const patients: Patient[] = [
  { patient_id: "demo-patient-001", full_name: "Alex Lim", risk_level: "high" },
  { patient_id: "demo-patient-002", full_name: "Priya Kumar", risk_level: "moderate" },
  { patient_id: "demo-patient-003", full_name: "Daniel Wong", risk_level: "low" },
  { patient_id: "demo-patient-004", full_name: "Nur Aina Hassan", risk_level: "moderate" },
  { patient_id: "demo-patient-005", full_name: "Kevin Ong", risk_level: "high" },
  { patient_id: "demo-patient-006", full_name: "Siti Mariam Yusof", risk_level: "low" },
];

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
  mode: AppointmentMode;
  reason: string;
  doctor_notes?: string;
  cancel_reason?: string;
};

export function createSeedData(now: Date): MockState {
  const today = formatInTimeZone(now, TIMEZONE, "yyyy-MM-dd");
  const nextMonday = shiftDate(today, (8 - weekdayOf(today)) % 7 || 7);
  const dayOff = shiftDate(nextMonday, 2);
  const eveningClinic = shiftDate(nextMonday, 3);
  const skipDayOff = new Set([dayOff]);
  const createdAt = subDays(now, 14).toISOString();

  const seeds: SeedAppointment[] = [
    { doctor: DR_TAN, patient: "demo-patient-001", day: businessDay(today, -5), time: "09:30", status: "completed", mode: "in_person", reason: "Blood pressure review", doctor_notes: "BP trending down. Continue home monitoring." },
    { doctor: DR_TAN, patient: "demo-patient-002", day: businessDay(today, -3), time: "14:00", status: "no_show", mode: "video", reason: "Cholesterol results discussion" },
    { doctor: DR_TAN, patient: "demo-patient-003", day: businessDay(today, -1), time: "10:00", status: "completed", mode: "in_person", reason: "Annual heart check" },
    { doctor: DR_TAN, patient: "demo-patient-001", day: businessDay(today, 1, skipDayOff), time: "09:00", status: "scheduled", mode: "in_person", reason: "Follow-up on risk assessment" },
    { doctor: DR_TAN, patient: "demo-patient-004", day: businessDay(today, 2, skipDayOff), time: "15:00", status: "scheduled", mode: "video", reason: "Discuss action plan progress" },
    { doctor: DR_TAN, patient: "demo-patient-003", day: businessDay(today, 3, skipDayOff), time: "11:00", status: "cancelled", mode: "in_person", reason: "Exercise plan check-in", cancel_reason: "Travelling for work" },
    { doctor: DR_TAN, patient: "demo-patient-002", day: businessDay(today, 6, skipDayOff), time: "10:30", status: "scheduled", mode: "in_person", reason: "Repeat cholesterol review" },
    { doctor: DR_NAIR, patient: "demo-patient-006", day: businessDay(today, -2), time: "14:30", status: "completed", mode: "in_person", reason: "Lifestyle consultation" },
    { doctor: DR_NAIR, patient: "demo-patient-005", day: businessDay(today, 2), time: "09:00", status: "scheduled", mode: "in_person", reason: "Chest discomfort follow-up" },
  ];

  const appointments: Appointment[] = seeds.map((seed, index) => ({
    appointment_id: `demo-appt-${String(index + 1).padStart(3, "0")}`,
    doctor_id: seed.doctor,
    patient_id: seed.patient,
    starts_at: at(seed.day, seed.time),
    ends_at: new Date(new Date(at(seed.day, seed.time)).getTime() + 30 * 60_000).toISOString(),
    status: seed.status,
    mode: seed.mode,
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
      doctor_id: index < 4 ? DR_TAN : DR_NAIR,
      assigned_at: createdAt,
    })),
    settings: [settingsFor(DR_TAN), settingsFor(DR_NAIR)],
    rules: [
      ...weeklyRules(DR_TAN, [["09:00", "12:00"], ["14:00", "17:00"]], ["09:00", "12:00"]),
      ...weeklyRules(DR_NAIR, [["08:30", "12:30"], ["14:00", "16:30"]], ["09:30", "12:30"]),
    ],
    exceptions: [
      { exception_id: "demo-exception-001", doctor_id: DR_TAN, date: dayOff, kind: "unavailable", start_time: null, end_time: null, note: "Conference day" },
      { exception_id: "demo-exception-002", doctor_id: DR_TAN, date: eveningClinic, kind: "extra", start_time: "17:00", end_time: "20:00", note: "Evening clinic" },
    ],
    appointments,
  };
}
