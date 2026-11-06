import type { AppointmentMode } from "../../../../lib/appointments/appointmentsService";

export type VisitDetails = {
  mode: AppointmentMode;
  reason: string;
  patient_notes: string;
};

export type WizardStep = 1 | 2;

/** Patients no longer fill in visit details; bookings use this reason and the doctor's first visit type. */
export const DEFAULT_REASON = "General consultation";

export const STEP_TITLES: Record<WizardStep, string> = {
  1: "Select a date",
  2: "Review and confirm",
};
