import { ChevronRight, RefreshCw } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge } from "../../../components/ui/Badge";
import { Button } from "../../../components/ui/Button";
import { Card } from "../../../components/ui/Card";
import { SummaryList } from "../../../components/workspace";
import { modelLabels } from "../../domain-expert/constants";
import { overviewChecks, overviewHeadline, type CheckStatus, type OverviewData } from "../overviewChecks";
import { performanceFacts } from "../performanceFacts";
import { ringgit } from "../summaries";
import { tabPath } from "../tabs";
import type { AiAssistant, Drift, Fairness, Overview as UsageData, Performance } from "../types";
import { useAdminData } from "../useAdminData";
import { formatDateTime } from "./parts";

type Loading<T> = { data?: T; error?: string };
/** The checks need less than each page does; the side panels also show some of the page's own figures. */
type PageData = Omit<OverviewData, "usage" | "performance" | "assistant"> & {
  usage: Loading<UsageData>;
  performance: Loading<Performance>;
  assistant: Loading<AiAssistant>;
};

const statusTags: Record<CheckStatus, { label: string; tone: "red" | "amber" | "green" | "slate" }> = {
  action: { label: "Action needed", tone: "red" },
  check: { label: "Worth checking", tone: "amber" },
  unavailable: { label: "Unavailable", tone: "slate" },
  early: { label: "Too early", tone: "slate" },
  checking: { label: "Checking…", tone: "slate" },
  ok: { label: "OK", tone: "green" },
};

/** Each area loads by itself, with the period its own page opens with, so the two never disagree. */
export function Overview({ requests }: { requests: Loading<number> & { reload: () => void } }) {
  const usage = useAdminData<UsageData>("overview?days=30");
  const performance = useAdminData<Performance>("performance");
  const fairness = useAdminData<Fairness>("fairness");
  const drift = useAdminData<Drift>("drift?days=90");
  const assistant = useAdminData<AiAssistant>("ai-assistant?days=30");
  return (
    <OverviewContent
      data={{ requests, usage, performance, fairness, drift, assistant }}
      onReload={() => [requests, usage, performance, fairness, drift, assistant].forEach((area) => area.reload())}
    />
  );
}

export function OverviewContent({ data, onReload }: { data: PageData; onReload?: () => void }) {
  const checks = overviewChecks(data);
  const headline = overviewHeadline(checks);
  return (
    <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
      <Card className="min-w-0 overflow-hidden">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 px-6 py-5">
          <div role="status">
            <h2 className="text-lg font-semibold text-slate-950">{headline.title}</h2>
            {headline.detail ? <p className="mt-1 text-sm text-slate-600">{headline.detail}</p> : null}
          </div>
          {onReload ? (
            <Button type="button" variant="secondary" onClick={onReload}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" /> Check again
            </Button>
          ) : null}
        </div>
        <ul className="divide-y divide-slate-100">
          {checks.map((check) => (
            <li key={check.id}>
              <Link
                to={tabPath(check.tab)}
                className="grid grid-cols-[minmax(0,1fr)_1rem] items-center gap-x-4 gap-y-2 px-6 py-4 transition hover:bg-cyan-50/50 focus:outline-none focus-visible:bg-cyan-50 sm:grid-cols-[8.5rem_minmax(0,1fr)_1rem]"
              >
                <span className="col-span-2 sm:col-span-1"><Badge tone={statusTags[check.status].tone}>{statusTags[check.status].label}</Badge></span>
                <span className="min-w-0">
                  <span className="block font-semibold text-slate-950">{check.area}</span>
                  <span className="block text-sm leading-6 text-slate-600">{check.text}</span>
                </span>
                <ChevronRight className="h-4 w-4 text-slate-500" aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
      </Card>
      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-1">
        <DefaultModel performance={data.performance.data} />
        <Last30Days usage={data.usage.data} assistant={data.assistant.data} />
      </div>
    </div>
  );
}

function DefaultModel({ performance }: { performance?: Performance }) {
  const model = performance?.models.find((item) => item.model_name === performance.default_model);
  if (!performance || !model) return null;
  return (
    <Card className="p-5">
      <h2 className="font-semibold text-slate-950">{modelLabels[model.model_name]}</h2>
      <p className="mt-1 text-sm text-slate-600">
        The clinicians&apos; default model, {performance.source === "saved" ? `last measured ${formatDateTime(performance.measured_at)}` : "on test patients"}
      </p>
      <SummaryList
        className="mt-1"
        rows={performanceFacts(performance, model).map((fact) => ({
          label: fact.label, value: fact.result, note: fact.target ? `Target: ${fact.target.text.toLowerCase()}` : undefined,
        }))}
      />
    </Card>
  );
}

function Last30Days({ usage, assistant }: { usage?: UsageData; assistant?: AiAssistant }) {
  const rows = [
    ...(usage ? [
      { label: "Clinician assessments", value: usage.clinician.total },
      { label: "Patient check-ins", value: usage.patient.total },
      { label: "People who used it", value: usage.active_users },
    ] : []),
    ...(assistant ? [
      { label: "Chat messages", value: assistant.chat.total },
      { label: "AI cost this month", value: ringgit(assistant.month.cost_rm), note: assistant.month.budget_rm ? `Budget RM${assistant.month.budget_rm}` : undefined },
    ] : []),
  ];
  if (!rows.length) return null;
  return (
    <Card className="p-5">
      <h2 className="font-semibold text-slate-950">Last 30 days</h2>
      <SummaryList className="mt-1" rows={rows} />
    </Card>
  );
}
