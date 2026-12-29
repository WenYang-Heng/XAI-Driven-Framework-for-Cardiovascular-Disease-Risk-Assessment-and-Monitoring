import type { LucideIcon } from "lucide-react";
import { Bot, ChartColumn, DatabaseZap, FileText, Gauge, History, LayoutDashboard, Scale, UserCheck } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { PageHeader, WorkspaceShell } from "../../components/workspace";
import { ActivityLog } from "./components/ActivityLog";
import { AiAssistant } from "./components/AiAssistant";
import { Drift } from "./components/Drift";
import { Fairness } from "./components/Fairness";
import { Overview } from "./components/Overview";
import { Performance } from "./components/Performance";
import { Reports } from "./components/Reports";
import { Usage } from "./components/Usage";
import { ExpertApplications } from "./ExpertApplications";
import { tabPath, type AdminTab } from "./tabs";
import { usePendingRequests } from "./usePendingRequests";

/** `menu` is the short name; the page title can say more. */
const pages: Record<AdminTab, { menu: string; title?: string; subtitle: string; icon: LucideIcon }> = {
  overview: { menu: "Overview", subtitle: "What needs you now, and the state of everything the app relies on.", icon: LayoutDashboard },
  usage: { menu: "Usage", subtitle: "How much CardioXAI is used, the results it gives and what failed.", icon: ChartColumn },
  assistant: { menu: "AI assistant", subtitle: "Whether the chatbot and action plan writer are safe, working and within budget.", icon: Bot },
  activity: { menu: "Activity log", subtitle: "Who signed in and what they did.", icon: History },
  performance: { menu: "Performance", title: "Model performance", subtitle: "Whether the clinicians' models are good enough to rely on.", icon: Gauge },
  fairness: { menu: "Fairness", subtitle: "Whether the model works as well for each sex and age group.", icon: Scale },
  drift: { menu: "Data drift", subtitle: "Whether the patients being assessed resemble those the model learned from.", icon: DatabaseZap },
  applications: { menu: "Clinician requests", subtitle: "People who registered as a domain expert and are asking for the clinician workspace.", icon: UserCheck },
  reports: { menu: "Reports", subtitle: "A monitoring report to print or export.", icon: FileText },
};
const groups: { label?: string; tabs: AdminTab[] }[] = [
  { tabs: ["overview", "applications"] },
  { label: "How the app is used", tabs: ["usage", "assistant", "activity"] },
  { label: "The risk models", tabs: ["performance", "fairness", "drift"] },
  { label: "For your records", tabs: ["reports"] },
];

type Props = { currentUser?: { fullName?: string; email?: string } | null; onLogout?: () => void };

export function AdminAIMonitoringPanel({ currentUser, onLogout }: Props) {
  const [params] = useSearchParams();
  const requested = params.get("tab") ?? "";
  const active = (Object.keys(pages).includes(requested) ? requested : "overview") as AdminTab;
  const failuresOnly = params.get("status") === "failed";
  const requests = usePendingRequests();
  const page = pages[active];

  return (
    <WorkspaceShell
      area="Administration"
      home="/admin"
      user={currentUser}
      onLogout={onLogout}
      groups={groups.map(({ label, tabs }) => ({
        label,
        items: tabs.map((tab) => ({
          id: tab, label: pages[tab].menu, icon: pages[tab].icon, to: tabPath(tab), active: tab === active,
          waiting: tab === "applications" ? requests.data : undefined,
        })),
      }))}
    >
      <div className="mx-auto w-full max-w-6xl">
        <PageHeader title={page.title ?? page.menu} subtitle={page.subtitle} />
        {active === "overview" ? <Overview requests={requests} /> : null}
        {active === "usage" ? <Usage /> : null}
        {active === "assistant" ? <AiAssistant /> : null}
        {active === "activity" ? <ActivityLog key={String(failuresOnly)} failuresOnly={failuresOnly} /> : null}
        {active === "performance" ? <Performance /> : null}
        {active === "fairness" ? <Fairness /> : null}
        {active === "drift" ? <Drift /> : null}
        {active === "applications" ? <ExpertApplications onReviewed={requests.reload} /> : null}
        {active === "reports" ? <Reports /> : null}
      </div>
    </WorkspaceShell>
  );
}
