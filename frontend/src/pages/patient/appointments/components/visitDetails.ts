import type { AppointmentMode } from "../../../../lib/appointments/appointmentsService";

export type VisitDetails = {
  mode: AppointmentMode;
  reason: string;
  patient_notes: string;
};

export type WizardStep = 1 | 2 | 3;

export const STEP_TITLES: Record<WizardStep, string> = {
  1: "Visit details",
  2: "Appointment time",
  3: "Review and confirm",
};
