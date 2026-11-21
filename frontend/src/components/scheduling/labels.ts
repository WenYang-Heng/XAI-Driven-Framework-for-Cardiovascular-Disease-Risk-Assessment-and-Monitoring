import type { AppointmentStatus, RiskLevel } from "../../lib/appointments/appointmentsService";

type Tone = "cyan" | "green" | "amber" | "red" | "slate";

export const STATUS_META: Record<AppointmentStatus, { label: string; tone: Tone }> = {
  scheduled: { label: "Scheduled", tone: "cyan" },
  completed: { label: "Completed", tone: "green" },
  cancelled: { label: "Cancelled", tone: "slate" },
  no_show: { label: "No-show", tone: "amber" },
};

export const RISK_META: Record<RiskLevel, { label: string; tone: Tone }> = {
  low: { label: "Low risk", tone: "green" },
  moderate: { label: "Moderate risk", tone: "amber" },
  high: { label: "High risk", tone: "red" },
};
