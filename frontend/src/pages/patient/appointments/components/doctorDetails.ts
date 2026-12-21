import type { Doctor } from "../../../../lib/appointments/appointmentsService";

/** Shown when the doctor has not added their clinic yet (doctor_profiles.clinic defaults to ''). */
export const CLINIC_PENDING = "Clinic to be confirmed";

/** Clinic name, or a "to be confirmed" note when the doctor has not set one. */
export const clinicName = (doctor: Doctor) => doctor.clinic_name.trim() || CLINIC_PENDING;

/** Address, or null so callers can hide the line. */
export const clinicAddress = (doctor: Doctor) => doctor.clinic_address.trim() || null;

/** Specialty, or null so callers can hide it. */
export const specialty = (doctor: Doctor) => doctor.specialty.trim() || null;
