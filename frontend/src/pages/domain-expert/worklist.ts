import type { AssessmentListItem, Overview } from "./types";

type Lists = Pick<Overview, "needs_review" | "rising_risk" | "follow_ups">;
type Entry = { row: AssessmentListItem; rise?: Lists["rising_risk"][number]; followUp?: Lists["follow_ups"][number] };

export type WorklistItem = {
  row: AssessmentListItem;
  /** Why it is on the list, most pressing first. */
  reasons: { text: string; urgent: boolean }[];
  action: "Review" | "Finish review" | "Reassess";
  to: string;
};

/**
 * One list of what is left to do: results to sign off and follow-ups that are due. An assessment that is there for
 * several reasons is one row, so a patient is not met three times on the same page.
 */
export function buildWorklist(overview: Lists): WorklistItem[] {
  const entries = new Map<string, Entry>();
  for (const row of overview.needs_review) entries.set(row.result_id, { row });
  for (const row of overview.follow_ups) entries.set(row.result_id, { ...entries.get(row.result_id), row, followUp: row });
  for (const rise of overview.rising_risk) {
    const entry = entries.get(rise.result_id);
    if (entry) entry.rise = rise;
  }
  // The sort keeps the server's order inside each step: highest risk first, then the earliest follow-up.
  return [...entries.values()].sort((a, b) => urgency(a) - urgency(b)).map(toItem);
}

/** Risk that went up on a result already signed off, with no follow-up due: worth seeing, but nothing is left to do. */
export function reviewedButRising(overview: Lists) {
  const listed = new Set([...overview.needs_review, ...overview.follow_ups].map((row) => row.result_id));
  return overview.rising_risk.filter((row) => !listed.has(row.result_id));
}

const signedOff = (row: AssessmentListItem) => row.review_status === "signed_off";
const urgentAlerts = (row: AssessmentListItem) => (row.safety?.alerts ?? []).filter((alert) => alert.severity === "urgent");
const category = (row: AssessmentListItem) => (row.safety ? row.safety.risk_category : row.risk_level);

function urgency({ row, rise, followUp }: Entry) {
  if (!signedOff(row) && urgentAlerts(row).length) return 0;
  if (followUp && followUp.days_until <= 0) return 1;
  if (signedOff(row)) return 5;
  if (category(row) === "high") return 2;
  return rise ? 3 : 4;
}

function toItem({ row, rise, followUp }: Entry): WorklistItem {
  const open = !signedOff(row);
  return {
    row,
    reasons: [
      ...(open ? urgentAlerts(row).map((alert) => ({ text: alert.title, urgent: true })) : []),
      ...(followUp ? [{ text: followUpText(followUp.days_until), urgent: followUp.overdue }] : []),
      ...(rise ? [{ text: riseText(rise), urgent: false }] : []),
      ...(open ? [{ text: row.review_status === "draft" ? "Review started, not signed off" : "Result not reviewed", urgent: false }] : []),
    ],
    action: !open ? "Reassess" : row.review_status === "draft" ? "Finish review" : "Review",
    to: open ? `/assessments/${row.result_id}` : `/assessments/new?patient=${row.patient_case_id}`,
  };
}

function followUpText(days: number) {
  if (days < 0) return `Follow-up ${-days} day${days === -1 ? "" : "s"} overdue`;
  if (days === 0) return "Follow-up due today";
  return days === 1 ? "Follow-up due tomorrow" : `Follow-up due in ${days} days`;
}

/** The change since the last visit. Scores that can't be compared come with a change of 0, so only the category is named. */
export function riseText(rise: Lists["rising_risk"][number]) {
  const [before, after] = [rise.previous_risk_level, category(rise)];
  const moved = before && after && before !== after ? `from ${before} to ${after}` : "";
  const points = (rise.change * 100).toFixed(1);
  if (rise.change <= 0) return `Risk went ${moved || "up"}`;
  return `Risk up ${points} points${moved ? `, ${moved}` : ""}`;
}
