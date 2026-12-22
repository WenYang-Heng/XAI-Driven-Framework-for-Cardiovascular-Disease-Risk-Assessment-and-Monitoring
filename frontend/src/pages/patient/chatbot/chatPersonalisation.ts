import type { ChatbotPageContext } from "./ChatbotContext";

/** Where an action chip under a reply takes the user. Handled by the dashboard (PatientDashboard.tsx). */
export type ChatAction = "book_appointment" | "new_reminder" | "open_action_plan" | "open_risk_explorer";

export type ChatActionChip = { id: ChatAction; label: string };

const asString = (value: unknown) => (typeof value === "string" && value.trim() ? value.trim() : null);

/** Buttons under the latest reply. The server picks them from the question; one for the page already open is left out. */
export function replyActions(ids: string[], context: ChatbotPageContext): ChatActionChip[] {
  const doctor = asString(context.assigned_doctor);
  const chips: Record<string, ChatActionChip & { openPage: boolean }> = {
    book_appointment: { id: "book_appointment", label: doctor ? `Book a session with ${doctor}` : "Book a session", openPage: context.active_page === "appointments" },
    new_reminder: { id: "new_reminder", label: "Set a reminder", openPage: context.page === "reminders" },
    open_action_plan: { id: "open_action_plan", label: "View Action Plan", openPage: context.page === "action_plan" },
  };
  return ids.flatMap((id) => (chips[id] && !chips[id].openPage ? [{ id: chips[id].id, label: chips[id].label }] : []));
}
