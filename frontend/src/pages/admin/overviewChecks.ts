import { aiSummary, driftSummary, fairnessFindings, list, MIN_AI_REQUESTS, performanceSummary } from "./summaries";
import type { AdminTab } from "./tabs";
import type { AiAssistant, Drift, Fairness, Overview, Performance } from "./types";

/** `action`: someone has to do something. `check`: worth looking into, nothing is broken. `early`: too little data to judge. */
export type CheckStatus = "action" | "check" | "unavailable" | "early" | "checking" | "ok";
export type Check = { id: string; area: string; status: CheckStatus; text: string; tab: AdminTab };

type Loading<T> = { data?: T; error?: string };
export type OverviewData = {
  /** How many people are waiting for clinician access. */
  requests: Loading<number>;
  usage: Loading<Pick<Overview, "days" | "failed_runs"> & { clinician: { total: number }; patient: { total: number } }>;
  performance: Loading<Pick<Performance, "source" | "default_model" | "models">>;
  fairness: Loading<Pick<Fairness, "model_name" | "attributes">>;
  drift: Loading<Parameters<typeof driftSummary>[0]>;
  assistant: Loading<Parameters<typeof aiSummary>[0]>;
};

type Verdict = Pick<Check, "status" | "text">;

const ORDER: CheckStatus[] = ["action", "check", "unavailable", "early", "checking", "ok"];

/** The state of every monitored area in one sentence each, what needs action first. Uses the same rules as the pages themselves. */
export function overviewChecks(data: OverviewData): Check[] {
  const checks: Check[] = [
    { id: "requests", area: "Clinician requests", tab: "applications", ...judge(data.requests, requestsVerdict) },
    { id: "service", area: "Model service", tab: "performance", ...serviceVerdict(data) },
    { id: "usage", area: "Risk estimates", tab: "usage", ...judge(data.usage, usageVerdict) },
    { id: "performance", area: "Model performance", tab: "performance", ...judge(data.performance, performanceVerdict) },
    { id: "fairness", area: "Fairness", tab: "fairness", ...judge(data.fairness, fairnessVerdict) },
    { id: "drift", area: "Data drift", tab: "drift", ...judge(data.drift, driftVerdict) },
    { id: "assistant", area: "AI assistant", tab: "assistant", ...judge(data.assistant, assistantVerdict) },
  ];
  return checks.sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status));
}

export function overviewHeadline(checks: Check[]): { title: string; detail: string } {
  const count = (status: CheckStatus) => checks.filter((check) => check.status === status).length;
  const [action, check, unavailable, early, checking] = (["action", "check", "unavailable", "early", "checking"] as const).map(count);
  const rest = list([
    ...(check ? [`${check} ${check === 1 ? "is" : "are"} worth checking`] : []),
    ...(unavailable ? [`${unavailable} could not be checked`] : []),
    ...(early ? [`${early} ${early === 1 ? "has" : "have"} too little data to judge`] : []),
  ]);
  return {
    title: action
      ? `${action} ${action === 1 ? "area needs" : "areas need"} action`
      : checking ? `Checking ${checking} ${checking === 1 ? "area" : "areas"}…` : "Nothing needs action",
    detail: rest ? `${rest}.` : checking || action ? "" : `All ${checks.length} areas are OK.`,
  };
}

function judge<T>({ data, error }: Loading<T>, verdict: (data: T) => Verdict): Verdict {
  if (error !== undefined) return { status: "unavailable", text: error };
  return data === undefined ? { status: "checking", text: "Checking…" } : verdict(data);
}

function requestsVerdict(waiting: number): Verdict {
  return waiting
    ? { status: "action", text: `${waiting} ${waiting === 1 ? "person is" : "people are"} waiting for clinician access` }
    : { status: "ok", text: "No one is waiting for clinician access" };
}

/** Performance is measured by the model service itself, so saved results or no results mean the service did not answer. */
function serviceVerdict({ performance }: OverviewData): Verdict {
  if (performance.error !== undefined || performance.data?.source === "saved") {
    return { status: "action", text: "The model service is not responding, so new risk estimates will fail" };
  }
  return performance.data ? { status: "ok", text: "The model service is responding" } : { status: "checking", text: "Checking…" };
}

function usageVerdict({ days, clinician, patient, failed_runs: failed }: NonNullable<OverviewData["usage"]["data"]>): Verdict {
  const given = clinician.total + patient.total;
  if (failed) return { status: "check", text: `${failed} of ${given + failed} risk estimates failed in the last ${days} days` };
  if (!given) return { status: "early", text: `No risk estimates in the last ${days} days` };
  return { status: "ok", text: `All ${given} risk estimates in the last ${days} days were given` };
}

function performanceVerdict(data: NonNullable<OverviewData["performance"]["data"]>): Verdict {
  const summary = performanceSummary(data);
  if (!summary) return { status: "unavailable", text: "There are no results for the default model" };
  if (data.source === "saved") return { status: "unavailable", text: `Not measured now. Last saved result: ${summary.title}` };
  return { status: summary.tone === "warning" ? "action" : summary.tone === "success" ? "ok" : "check", text: summary.title };
}

function fairnessVerdict({ attributes }: NonNullable<OverviewData["fairness"]["data"]>): Verdict {
  const findings = attributes.flatMap((attribute) => fairnessFindings(attribute));
  if (!findings.length) return { status: "ok", text: "No clear difference between sex and age groups" };
  return { status: "check", text: findings.length === 1 ? findings[0] : `${findings.length} differences between groups. The first: ${findings[0]}` };
}

function driftVerdict(data: NonNullable<OverviewData["drift"]["data"]>): Verdict {
  const summary = driftSummary(data);
  if (summary.tone !== "warning") return { status: data.ready ? "ok" : "early", text: summary.title };
  const outside = data.records_outside_training;
  return {
    status: "check",
    text: outside ? `${outside} of ${data.current_size} assessments had a value outside the range the model learned from` : summary.title,
  };
}

function assistantVerdict(data: NonNullable<OverviewData["assistant"]["data"]>): Verdict {
  const summary = aiSummary(data);
  // aiSummary calls both too little data and a high failure rate "soft"; only the second is a reason to look.
  const enough = data.requests.total >= MIN_AI_REQUESTS;
  const status = summary.tone === "warning" ? "action" : summary.tone === "success" ? "ok" : enough ? "check" : "early";
  return { status, text: summary.title };
}
