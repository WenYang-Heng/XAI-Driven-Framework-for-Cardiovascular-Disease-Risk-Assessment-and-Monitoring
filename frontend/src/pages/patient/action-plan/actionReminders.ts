import type { ReminderRecord } from "../reminders/reminderApi";
import type { PlanItem } from "./types";

const ACTION_LINK = "action_item:";

export const actionItemLink = (itemId: string) => `${ACTION_LINK}${itemId}`;

/** Scheduled reminders linked to an action (created with "Remind me"). */
export function remindersFor(reminders: ReminderRecord[], itemId: string) {
  return reminders.filter((reminder) => reminder.linked_item === actionItemLink(itemId) && reminder.status === "scheduled");
}

/**
 * Scheduled reminders for actions that are not in the current plan. Only the latest plan is shown, so these
 * describe actions the user can no longer see. Appointment, recheck and personal reminders are never included.
 */
export function outdatedActionReminders(reminders: ReminderRecord[], planItems: Pick<PlanItem, "id">[]) {
  const current = new Set(planItems.map((item) => actionItemLink(item.id)));
  return reminders.filter(
    (reminder) => reminder.status === "scheduled" && reminder.linked_item?.startsWith(ACTION_LINK) && !current.has(reminder.linked_item),
  );
}

/** Actions to offer a reminder for: those with a goal and no reminder yet. */
export function actionsWithoutReminder(reminders: ReminderRecord[], planItems: PlanItem[]) {
  return planItems.filter((item) => item.goal && remindersFor(reminders, item.id).length === 0);
}
