import { format, startOfWeek } from "date-fns";
import type { Goal, PlanItem, Weekday } from "./types";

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

/** "Mon, Wed, Fri", "Every day", "3 days a week" or "One-time goal". */
export function goalLabel(goal: Goal) {
  if (isOneOff(goal)) return "One-time goal";
  if (goal.suggestedDays.length === 7) return "Every day";
  return goal.suggestedDays.length ? daysLabel(goal.suggestedDays) : `${goal.sessionsPerWeek} days a week`;
}

/** AI-written text sometimes starts in lower case ("doctor visits"); show it in sentence case. */
export function sentenceCase(text: string | null | undefined) {
  const value = (text ?? "").trim();
  return value ? value.charAt(0).toUpperCase() + value.slice(1) : value;
}

/**
 * Actions the plan rules add for safety (server-api config/action_plan_rules.yaml, items.required):
 * seeing a doctor before new exercise, an urgent blood pressure review, and a check-up after a high estimate.
 * They can't be removed or swapped from the card, and offer a direct "Book appointment".
 */
export const SAFETY_REQUIRED_FACTORS = new Set(["activity_safety", "bp_urgent", "high_risk"]);
export const isSafetyRequired = (item: PlanItem) => SAFETY_REQUIRED_FACTORS.has(item.factorKey);

/**
 * Progress the user logs on each action ("Log today" / "Mark completed"). There is no server table for this
 * (check-ins were dropped in migration 014), so it is kept in this browser, per user and plan.
 */
export type ProgressLog = Record<string, string[]>;

const storageKey = (userId: string, planId: string) => `cardioxai.actionProgress.v1.${userId}.${planId}`;
export const todayKey = (date = new Date()) => format(date, "yyyy-MM-dd");

export function readProgress(userId: string, planId: string): ProgressLog {
  try {
    const raw = window.localStorage.getItem(storageKey(userId, planId));
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === "object" ? (parsed as ProgressLog) : {};
  } catch {
    return {};
  }
}

export function writeProgress(userId: string, planId: string, log: ProgressLog) {
  try {
    window.localStorage.setItem(storageKey(userId, planId), JSON.stringify(log));
  } catch {
    // Storage can be unavailable (private mode); progress then lasts for this visit only.
  }
}

/** Days logged in the current Monday-to-Sunday week. */
export function countThisWeek(days: string[] = [], now = new Date()) {
  const weekStart = todayKey(startOfWeek(now, { weekStartsOn: 1 }));
  const today = todayKey(now);
  return days.filter((day) => day >= weekStart && day <= today).length;
}
