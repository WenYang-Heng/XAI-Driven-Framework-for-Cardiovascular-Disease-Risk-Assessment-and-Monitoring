import { useState } from "react";
import { addDays, format } from "date-fns";
import { CalendarPlus, Stethoscope, X } from "lucide-react";
import { Button } from "../../../../components/ui/Button";
import type { AssessmentHistoryItem } from "../../assessment-history/AssessmentHistoryPage";
import type { FollowUpRequest } from "./BookingWizard";

/**
 * Suggests booking a review after an elevated risk estimate. These windows are app suggestions
 * for a prototype, not clinical guidance; the wording says so and avoids urgency claims.
 */
const FOLLOW_UP_RULES = {
  high: { days: 14, window: "within the next 2 weeks", reason: "Follow-up: high estimated risk", verb: "booking a review" },
  moderate: { days: 90, window: "within the next 3 months", reason: "Follow-up: moderate estimated risk", verb: "a check-in" },
} as const;

const dismissKey = (userId: string) => `cardioxai.followup.dismissed:${userId}`;

function readDismissed(userId: string) {
  try {
    return window.localStorage.getItem(dismissKey(userId));
  } catch {
    return null;
  }
}

/** The newest assessment by date (the history list is not guaranteed to be sorted). */
export function latestAssessment(items: AssessmentHistoryItem[]) {
  const dateOf = (item: AssessmentHistoryItem) => new Date(item.assessed_at ?? item.created_at ?? 0).getTime();
  return items.reduce<AssessmentHistoryItem | null>((latest, item) => (!latest || dateOf(item) > dateOf(latest) ? item : latest), null);
}

export function followUpFor(assessment: AssessmentHistoryItem | null): (FollowUpRequest & { level: "high" | "moderate" }) | null {
  if (!assessment || (assessment.risk_category !== "high" && assessment.risk_category !== "moderate")) return null;
  const rule = FOLLOW_UP_RULES[assessment.risk_category];
  return { level: assessment.risk_category, reason: rule.reason, suggestBefore: addDays(new Date(), rule.days) };
}

export function FollowUpPrompt({
  userId,
  assessment,
  doctorName,
  onBook,
}: {
  userId: string;
  assessment: AssessmentHistoryItem;
  /** null until the patient has chosen a clinician. */
  doctorName: string | null;
  onBook: (followUp: FollowUpRequest) => void;
}) {
  const [dismissedId, setDismissedId] = useState(() => readDismissed(userId));
  const followUp = followUpFor(assessment);
  if (!followUp || dismissedId === assessment.assessment_id) return null;

  const rule = FOLLOW_UP_RULES[followUp.level];
  const isHigh = followUp.level === "high";
  const assessedOn = assessment.assessed_at ?? assessment.created_at;

  const dismiss = () => {
    try {
      window.localStorage.setItem(dismissKey(userId), assessment.assessment_id);
    } catch {
      // Without storage the prompt is hidden for this visit only.
    }
    setDismissedId(assessment.assessment_id);
  };

  return (
    <section
      aria-label="Suggested follow-up"
      className={`relative grid gap-4 rounded-[22px] border p-5 pr-12 sm:grid-cols-[auto_1fr_auto] sm:items-center ${
        isHigh ? "border-amber-200 bg-amber-50" : "border-cyan-100 bg-cyan-50"
      }`}
    >
      <span
        className={`grid h-11 w-11 place-items-center rounded-2xl ${isHigh ? "bg-amber-100 text-amber-700" : "bg-cyan-100 text-cyan-700"}`}
      >
        <Stethoscope aria-hidden="true" className="h-5 w-5" />
      </span>
      <div className="grid gap-1">
        <h3 className="font-bold tracking-tight text-slate-950">
          {isHigh ? "Consider booking a follow-up" : "A check-in may be helpful"}
        </h3>
        <p className="text-sm leading-6 text-slate-700">
          Your latest assessment{assessedOn ? ` (${format(new Date(assessedOn), "d MMM yyyy")})` : ""} estimated a{" "}
          <strong>{followUp.level}</strong> cardiovascular risk. Consider {rule.verb}{doctorName ? ` with ${doctorName}` : ""} {rule.window} to talk it
          through.
        </p>
        {isHigh ? (
          <p className="text-xs leading-5 text-slate-600">
            This is a suggestion from the app, not a diagnosis. If you have symptoms such as chest pain or shortness of breath,
            seek urgent medical care instead of waiting for an appointment.
          </p>
        ) : null}
      </div>
      <Button onClick={() => onBook(followUp)} className="shrink-0">
        <CalendarPlus aria-hidden="true" className="h-4 w-4" />
        Book follow-up
      </Button>
      <button
        type="button"
        aria-label="Dismiss follow-up suggestion"
        title="Dismiss"
        onClick={dismiss}
        className="absolute right-3 top-3 grid h-8 w-8 place-items-center rounded-full text-slate-500 transition hover:bg-white/70 hover:text-slate-800"
      >
        <X aria-hidden="true" className="h-4 w-4" />
      </button>
    </section>
  );
}
