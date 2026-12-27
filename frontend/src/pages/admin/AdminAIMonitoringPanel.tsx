import type { LucideIcon } from "lucide-react";
import { Activity as Pulse, Bot, DatabaseZap, FileText, Gauge, History, LayoutDashboard, LogOut, Scale, UserCheck } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { Activity } from "./components/Activity";
import { ActivityLog } from "./components/ActivityLog";
import { AiAssistant } from "./components/AiAssistant";
import { Drift } from "./components/Drift";
import { Fairness } from "./components/Fairness";
import { Performance } from "./components/Performance";
import { Reports } from "./components/Reports";
import { ExpertApplications } from "./ExpertApplications";

type AdminTab = "overview" | "performance" | "fairness" | "drift" | "assistant" | "activity" | "reports" | "applications";

const tabs: Record<AdminTab, { title: string; subtitle: string; icon: LucideIcon }> = {
  overview: { title: "Assessment Activity", subtitle: "How much CardioXAI is used, the results it gives and what failed.", icon: LayoutDashboard },
  performance: { title: "Model Performance", subtitle: "Whether the clinicians' models are good enough to rely on.", icon: Gauge },
  fairness: { title: "Fairness and Bias", subtitle: "Whether the model works as well for each sex and age group.", icon: Scale },
  drift: { title: "Data Drift", subtitle: "Whether the patients being assessed resemble those the model learned from.", icon: DatabaseZap },
  assistant: { title: "AI Assistant", subtitle: "Whether the chatbot and action plan writer are safe, working and within budget.", icon: Bot },
  activity: { title: "Activity Log", subtitle: "Who signed in and what they did.", icon: History },
  reports: { title: "Reports", subtitle: "A monitoring report to print or export.", icon: FileText },
  applications: { title: "Domain Expert Requests", subtitle: "Review requests for clinician access.", icon: UserCheck },
};
const entries = Object.entries(tabs) as [AdminTab, (typeof tabs)[AdminTab]][];

export function AdminAIMonitoringPanel({ onLogout }: { onLogout?: () => void }) {
  const [params, setParams] = useSearchParams();
  const requested = params.get("tab") ?? "";
  const active = (entries.some(([id]) => id === requested) ? requested : "overview") as AdminTab;
  const open = (tab: AdminTab) => setParams(tab === "overview" ? {} : { tab });
  const failuresOnly = params.get("status") === "failed";

  return (
    <main className="flex min-h-screen bg-[#F8FAFC] text-slate-950">
      <aside className="hidden w-[260px] shrink-0 border-r border-slate-200 bg-white px-4 py-5 lg:block print:hidden">
        <div className="rounded-[22px] bg-slate-950 p-5 text-white">
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-cyan-400/20 text-cyan-200"><Pulse className="h-6 w-6" /></div>
          <h1 className="mt-4 text-xl font-bold">CardioXAI</h1>
          <p className="mt-1 text-sm text-slate-300">Administration</p>
        </div>
        <nav className="mt-5 space-y-2" aria-label="Admin sections">
          {entries.map(([id, { title, icon: Icon }]) => (
            <button
              key={id} type="button" onClick={() => open(id)} aria-current={active === id ? "page" : undefined}
              className={`flex w-full items-center gap-3 rounded-2xl px-4 py-3 text-left text-sm font-semibold transition ${
                active === id ? "bg-cyan-50 text-cyan-700 ring-1 ring-cyan-100" : "text-slate-600 hover:bg-slate-100 hover:text-slate-950"
              }`}
            >
              <Icon className="h-5 w-5 shrink-0" aria-hidden="true" /> {title}
            </button>
          ))}
        </nav>
      </aside>

      <section className="min-w-0 flex-1 px-5 py-5 lg:px-8 print:p-0">
        <div className="mx-auto w-full max-w-6xl">
          <label className="mb-4 block text-sm font-semibold text-slate-700 lg:hidden print:hidden">
            Admin section
            <select
              className="mt-2 block min-h-11 w-full rounded-xl border border-slate-200 bg-white px-3"
              value={active} onChange={(event) => open(event.target.value as AdminTab)}
            >
              {entries.map(([id, { title }]) => <option key={id} value={id}>{title}</option>)}
            </select>
          </label>
          <header className="flex flex-wrap items-center justify-between gap-4 rounded-[24px] border border-white bg-white/80 px-5 py-5 shadow-soft print:hidden">
            <div>
              <h2 className="text-2xl font-bold tracking-tight">{tabs[active].title}</h2>
              <p className="mt-1 text-sm leading-6 text-slate-600">{tabs[active].subtitle}</p>
            </div>
            {onLogout ? <Button variant="secondary" onClick={onLogout}><LogOut className="h-4 w-4" aria-hidden="true" /> Logout</Button> : null}
          </header>
          <div className="mt-7 print:mt-0">
            {active === "overview" ? <Activity onShowFailures={() => setParams({ tab: "activity", status: "failed" })} /> : null}
            {active === "performance" ? <Performance /> : null}
            {active === "fairness" ? <Fairness /> : null}
            {active === "drift" ? <Drift /> : null}
            {active === "assistant" ? <AiAssistant /> : null}
            {active === "activity" ? <ActivityLog key={String(failuresOnly)} failuresOnly={failuresOnly} /> : null}
            {active === "reports" ? <Reports /> : null}
            {active === "applications" ? <ExpertApplications /> : null}
          </div>
        </div>
      </section>
    </main>
  );
}
