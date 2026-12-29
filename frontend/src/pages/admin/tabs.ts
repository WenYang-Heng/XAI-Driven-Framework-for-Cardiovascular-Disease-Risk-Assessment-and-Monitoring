export type AdminTab =
  | "overview" | "usage" | "assistant" | "activity" | "performance" | "fairness" | "drift" | "applications" | "reports";

/** Every admin page's address, so links, reloads and the back button work. */
export const tabPath = (tab: AdminTab) => (tab === "overview" ? "/admin" : `/admin?tab=${tab}`);
