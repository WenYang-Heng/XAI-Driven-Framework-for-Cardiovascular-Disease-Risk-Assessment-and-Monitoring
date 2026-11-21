import type { Goal, Weekday } from "./types";

/** A single task such as booking a check-up: done once, on no particular day. */
export const isOneOff = (goal: Goal) => goal.sessionsPerWeek <= 1 && goal.suggestedDays.length === 0;

const DAY_SHORT: Record<Weekday, string> = {
  monday: "Mon",
  tuesday: "Tue",
  wednesday: "Wed",
  thursday: "Thu",
  friday: "Fri",
  saturday: "Sat",
  sunday: "Sun",
};

export function daysLabel(days: Weekday[]) {
  return days.map((day) => DAY_SHORT[day]).join(", ");
}

/** "Mon, Wed, Fri", "Every day" or "Once". */
export function goalLabel(goal: Goal) {
  if (isOneOff(goal)) return "Once";
  if (goal.suggestedDays.length === 7) return "Every day";
  return goal.suggestedDays.length ? daysLabel(goal.suggestedDays) : `${goal.sessionsPerWeek} days`;
}
