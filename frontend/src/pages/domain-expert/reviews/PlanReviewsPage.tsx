import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { formatDistanceToNow } from "date-fns";
import { ChevronRight, ClipboardCheck } from "lucide-react";
import { Badge } from "../../../components/ui/Badge";
import { Card } from "../../../components/ui/Card";
import { PageHeader } from "../components/Layout";
import { EmptyState, ErrorBanner, LoadingCard } from "../components/Shared";
import { reviewsApi, ReviewApiError, type QueueEntry, type QueueStatus } from "../reviewsApi";
import { FLAG_LABELS, PRIORITY_LABELS, QUEUE_TABS } from "./reviewLabels";

/** Action plans from the doctor's patients, by review state. Order comes from the server (urgent first). */
export function PlanReviewsPage() {
  const [params, setParams] = useSearchParams();
  const tab = (QUEUE_TABS.find((entry) => entry.status === params.get("tab"))?.status ?? "not_reviewed") as QueueStatus;
  const [plans, setPlans] = useState<QueueEntry[] | null>(null);
  const [error, setError] = useState<ReviewApiError | null>(null);

  useEffect(() => {
    let current = true;
    setPlans(null);
    setError(null);
    reviewsApi
      .queue(tab)
      .then((rows) => current && setPlans(rows))
      .catch((caught: ReviewApiError) => current && setError(caught));
    return () => {
      current = false;
    };
  }, [tab]);

  const activeTab = QUEUE_TABS.find((entry) => entry.status === tab)!;

  return (
    <>
      <PageHeader
        title="Plan reviews"
        subtitle="Action plans your patients asked you to look at, or that a safety rule sent back to you. A review means you looked at the plan; it is not a prescription."
      />

      <div role="tablist" aria-label="Review status" className="mb-5 flex flex-wrap gap-2">
        {QUEUE_TABS.map((entry) => (
          <button
            key={entry.status}
            type="button"
            role="tab"
            aria-selected={entry.status === tab}
            onClick={() => setParams(entry.status === "not_reviewed" ? {} : { tab: entry.status })}
            className={`flex min-h-10 items-center gap-2 rounded-2xl px-4 text-sm font-semibold transition focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 ${
              entry.status === tab ? "bg-slate-950 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
            }`}
          >
            {entry.label}
            {entry.status === tab && plans ? <span className="text-xs font-medium opacity-80">{plans.length}</span> : null}
          </button>
        ))}
      </div>

      {error ? (
        <ErrorBanner message={error.message} details={error.issues} />
      ) : !plans ? (
        <LoadingCard label="Loading plans…" />
      ) : !plans.length ? (
        <EmptyState icon={ClipboardCheck} title={`No plans: ${activeTab.label.toLowerCase()}`} description={activeTab.empty} />
      ) : (
        <Card className="divide-y divide-slate-100 overflow-hidden">
          {plans.map((entry) => (
            <QueueRow key={entry.action_plan_id} entry={entry} />
          ))}
        </Card>
      )}
    </>
  );
}

function QueueRow({ entry }: { entry: QueueEntry }) {
  const priority = PRIORITY_LABELS[entry.priority];
  const flags = [
    ...entry.review_flags.map((flag) => FLAG_LABELS[flag] ?? flag),
    ...(entry.modified_since_review ? ["Changed since review"] : []),
  ];
  const since = entry.requested_at ?? entry.created_at;

  return (
    <Link
      to={`/reviews/${entry.action_plan_id}`}
      className="flex flex-col gap-2 px-5 py-4 transition hover:bg-slate-50 focus:outline-none focus-visible:bg-cyan-50 sm:flex-row sm:items-center sm:gap-4"
    >
      <Badge tone={priority.tone} className="w-fit shrink-0">
        {priority.label}
      </Badge>
      <div className="min-w-0 flex-1">
        <p className="font-semibold text-slate-950">{entry.patient_name}</p>
        <p className="truncate text-sm text-slate-500">{entry.title || "Action plan"}</p>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {flags.map((flag) => (
          <span key={flag} className="rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 ring-1 ring-amber-200">
            {flag}
          </span>
        ))}
      </div>
      <p className="shrink-0 text-xs text-slate-500">
        {since ? `${entry.requested_at ? "Asked" : "Made"} ${formatDistanceToNow(new Date(since), { addSuffix: true })}` : null}
      </p>
      <ChevronRight aria-hidden="true" className="hidden h-4 w-4 shrink-0 text-slate-400 sm:block" />
    </Link>
  );
}

/** Small card for Home: how many plans are waiting (hidden when none or when the queue can't be read). */
export function PlanReviewsCard() {
  const [count, setCount] = useState<number | null>(null);
  useEffect(() => {
    let current = true;
    reviewsApi
      .queue("not_reviewed")
      .then((rows) => current && setCount(rows.length))
      .catch(() => current && setCount(null));
    return () => {
      current = false;
    };
  }, []);
  if (!count) return null;
  return (
    <Link
      to="/reviews"
      className="mb-6 flex items-center gap-3 rounded-[20px] border border-amber-200 bg-amber-50 px-5 py-4 text-amber-900 transition hover:bg-amber-100 focus:outline-none focus-visible:ring-4 focus-visible:ring-amber-100"
    >
      <ClipboardCheck aria-hidden="true" className="h-5 w-5 shrink-0" />
      <span className="flex-1 text-sm font-semibold">
        {count} {count === 1 ? "plan" : "plans"} waiting for review
      </span>
      <ChevronRight aria-hidden="true" className="h-4 w-4" />
    </Link>
  );
}
