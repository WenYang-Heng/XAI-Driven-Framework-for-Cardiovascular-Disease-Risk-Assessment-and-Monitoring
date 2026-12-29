import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { formatDistanceToNow } from "date-fns";
import { ChevronRight, ClipboardCheck } from "lucide-react";
import { Badge } from "../../../components/ui/Badge";
import { Card } from "../../../components/ui/Card";
import { PageHeader, Segments } from "../../../components/workspace";
import { EmptyState, ErrorBanner, LoadingCard } from "../components/Shared";
import { reviewsApi, ReviewApiError, type QueueEntry, type QueueStatus } from "../reviewsApi";
import { flagLabels, PRIORITY_LABELS, QUEUE_TABS } from "./reviewLabels";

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
      <PageHeader title="Plan reviews" subtitle="Action plans written for your patients, most urgent first." />

      <div className="mb-5">
        <Segments
          label="Review status"
          value={tab}
          options={QUEUE_TABS.map((entry) => ({
            value: entry.status, label: entry.label, count: entry.status === tab ? plans?.length : undefined,
          }))}
          onChange={(status) => setParams(status === "not_reviewed" ? {} : { tab: status })}
        />
      </div>

      {error ? (
        <ErrorBanner message={error.message} details={error.issues} />
      ) : !plans ? (
        <LoadingCard label="Loading plans…" />
      ) : !plans.length ? (
        <EmptyState icon={ClipboardCheck} title={activeTab.empty} />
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
    ...flagLabels(entry.review_flags),
    ...(entry.modified_since_review ? ["Changed since review"] : []),
  ];
  const since = entry.requested_at ?? entry.created_at;

  return (
    <Link
      to={`/reviews/${entry.action_plan_id}`}
      className="grid gap-x-4 gap-y-2 px-5 py-4 transition hover:bg-cyan-50/50 focus:outline-none focus-visible:bg-cyan-50 sm:grid-cols-[6rem_minmax(0,1fr)_auto_1rem] sm:items-center"
    >
      <Badge tone={priority.tone} className="w-fit">
        {priority.label}
      </Badge>
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-2 font-semibold text-slate-950">
          {entry.patient_name}
          {flags.map((flag) => <Badge key={flag} tone="amber">{flag}</Badge>)}
        </p>
        <p className="truncate text-sm text-slate-600">{entry.title || "Action plan"}</p>
      </div>
      <p className="text-sm text-slate-600">
        {since ? `${entry.requested_at ? "Asked" : "Made"} ${formatDistanceToNow(new Date(since), { addSuffix: true })}` : null}
      </p>
      <ChevronRight aria-hidden="true" className="hidden h-4 w-4 shrink-0 text-slate-400 sm:block" />
    </Link>
  );
}
