import { useEffect, useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { AlertTriangle, CalendarClock, ClipboardCheck, ClipboardList, Plus, TrendingUp, Users } from 'lucide-react';
import type { AssessmentListItem, Overview, RiskLevel } from '../types';
import { ApiError, clinicianApi } from '../api';
import { useClinician } from '../ClinicianContext';
import { formatDate, riskLabel } from '../utils';
import { Card, CardHeader } from '../../../components/ui/Card';
import { Button } from '../../../components/ui/Button';
import { PageHeader } from '../components/Layout';
import { EmptyState, ErrorBanner, LoadingCard, MetricCard, ReviewStatusBadge, RiskPill } from '../components/Shared';
import { PlanReviewsCard } from '../reviews/PlanReviewsPage';

type AttentionTab = "review" | "rising" | "follow_ups";

const bandColors: Record<RiskLevel, string> = { low: "bg-emerald-500", moderate: "bg-amber-400", high: "bg-red-500" };

export function HomePage() {
  const { clinicianId, currentUser } = useClinician();
  const navigate = useNavigate();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [tab, setTab] = useState<AttentionTab>("review");

  useEffect(() => {
    let current = true;
    clinicianApi
      .overview(clinicianId)
      .then((body) => current && setOverview(body))
      .catch((caught: ApiError) => current && setError(caught));
    return () => {
      current = false;
    };
  }, [clinicianId]);

  const firstName = currentUser?.fullName?.split(" ")[0];
  const isEmpty = overview !== null && !overview.recent.length;
  const header = (
    <PageHeader
      title={`${greeting()}${firstName ? `, ${firstName}` : ""}`}
      subtitle={new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}
      actions={
        isEmpty ? undefined : (
          <Button onClick={() => navigate("/assessments/new")}>
            <Plus className="h-4 w-4" />
            New assessment
          </Button>
        )
      }
    />
  );
  // Shown on every state of Home (the plan review queue does not depend on the clinician's assessments).
  const reviews = <PlanReviewsCard />;

  if (error) {
    return <>{header}{reviews}<ErrorBanner message={error.message} details={error.details} /></>;
  }
  if (!overview) {
    return <>{header}{reviews}<LoadingCard label="Loading your overview…" /></>;
  }

  const { counts } = overview;
  if (!overview.recent.length) {
    return (
      <>
        {header}
        {reviews}
        <EmptyState
          icon={ClipboardList}
          title="No assessments yet"
          description="Run your first 10-year CVD risk assessment."
          actionLabel="New assessment"
          onAction={() => navigate("/assessments/new")}
        />
      </>
    );
  }

  const monthTrend = counts.assessments_this_month - counts.assessments_last_month;
  const attention: Record<AttentionTab, { label: string; count: number }> = {
    review: { label: "Needs your review", count: overview.needs_review.length },
    rising: { label: "Rising risk", count: overview.rising_risk.length },
    follow_ups: { label: "Follow-ups due", count: overview.follow_ups.length },
  };

  return (
    <>
      {header}
      {reviews}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          icon={ClipboardList}
          label="Assessments this month"
          value={String(counts.assessments_this_month)}
          detail={`${monthTrend >= 0 ? "+" : ""}${monthTrend} vs last month`}
        />
        <MetricCard icon={Users} label="Active patients" value={String(counts.active_patients)} tone="slate" />
        <MetricCard
          icon={ClipboardCheck}
          label="Awaiting your sign-off"
          value={String(counts.awaiting_sign_off)}
          tone={counts.awaiting_sign_off ? "amber" : "green"}
        />
        <MetricCard
          icon={AlertTriangle}
          label="High risk this month"
          value={String(counts.high_risk_this_month)}
          detail="≥ 20% or by guideline"
          tone={counts.high_risk_this_month ? "red" : "slate"}
        />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <Card className="p-6">
          <CardHeader title="Needs attention" />
          <div className="mt-5 flex flex-wrap gap-2">
            {(Object.keys(attention) as AttentionTab[]).map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => setTab(key)}
                className={`flex min-h-10 items-center gap-2 rounded-2xl px-4 text-sm font-semibold transition ${
                  tab === key ? "bg-slate-950 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {attention[key].label}
                <span className={`rounded-full px-2 text-xs ${tab === key ? "bg-white/20" : "bg-white"}`}>{attention[key].count}</span>
              </button>
            ))}
          </div>

          <div className="mt-5 space-y-2">
            {tab === "review" ? (
              <AttentionList
                empty="All signed off."
                rows={overview.needs_review.map((row) => ({
                  row,
                  detail: `Assessed ${formatDate(row.assessed_at)}`,
                  badge: <ReviewStatusBadge status={row.review_status} />,
                }))}
              />
            ) : null}
            {tab === "rising" ? (
              <AttentionList
                empty="No rising risk."
                rows={overview.rising_risk.map((row) => ({
                  row,
                  detail: `${riskLabel(row.previous_risk_level)} → ${riskLabel(row.safety?.risk_category ?? row.risk_level)}`,
                  badge: (
                    <span className="flex items-center gap-1 text-sm font-bold text-red-600">
                      <TrendingUp className="h-4 w-4" />Rising
                    </span>
                  ),
                }))}
              />
            ) : null}
            {tab === "follow_ups" ? (
              <AttentionList
                empty="No follow-ups due."
                rows={overview.follow_ups.map((row) => ({
                  row,
                  detail: `Follow-up ${formatDate(row.follow_up_on)}`,
                  badge: (
                    <span className={`flex items-center gap-1 text-sm font-bold ${row.overdue ? "text-red-600" : "text-amber-600"}`}>
                      <CalendarClock className="h-4 w-4" />
                      {row.overdue ? `${-row.days_until} days overdue` : row.days_until === 0 ? "Today" : `In ${row.days_until} days`}
                    </span>
                  ),
                }))}
              />
            ) : null}
          </div>
        </Card>

        <div className="space-y-6">
          <RiskMix mix={overview.risk_mix} />
          <Card className="p-6">
            <CardHeader title="Recent assessments" action={<Link to="/assessments" className="text-sm font-semibold text-cyan-700">View all</Link>} />
            <ul className="mt-4 divide-y divide-slate-100">
              {overview.recent.map((row) => (
                <li key={row.result_id}>
                  <Link to={`/assessments/${row.result_id}`} className="flex items-center justify-between gap-3 py-3 hover:text-cyan-700">
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-semibold text-slate-900">{patientName(row)}</span>
                      <span className="block text-xs text-slate-500">{formatDate(row.assessed_at)}</span>
                    </span>
                    <RiskPill outcome={row.outcome} level={row.risk_level} score={row.risk_score} safety={row.safety} />
                  </Link>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>
    </>
  );
}

function AttentionList({ rows, empty }: { rows: { row: AssessmentListItem; detail: string; badge: ReactNode }[]; empty: string }) {
  if (!rows.length) {
    return <p className="rounded-2xl bg-slate-50 p-4 text-sm text-slate-600">{empty}</p>;
  }
  return (
    <>
      {rows.map(({ row, detail, badge }) => (
        <Link
          key={row.result_id}
          to={`/assessments/${row.result_id}`}
          className="flex flex-col gap-3 rounded-2xl border border-slate-200 p-4 transition hover:border-cyan-200 hover:bg-cyan-50/40 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="min-w-0">
            <p className="truncate font-semibold text-slate-900">{patientName(row)}</p>
            <p className="text-xs text-slate-500">{detail}</p>
          </div>
          <div className="flex items-center gap-3">
            {badge}
            <RiskPill outcome={row.outcome} level={row.risk_level} score={row.risk_score} safety={row.safety} />
          </div>
        </Link>
      ))}
    </>
  );
}

/** Low / moderate / high split of each patient's latest result. */
function RiskMix({ mix }: { mix: Record<RiskLevel, number> }) {
  const total = mix.low + mix.moderate + mix.high;
  return (
    <Card className="p-6">
      <CardHeader title="Patient risk mix" />
      {total ? (
        <>
          <div className="mt-5 flex h-4 overflow-hidden rounded-full bg-slate-100">
            {(["low", "moderate", "high"] as RiskLevel[]).map((level) =>
              mix[level] ? <div key={level} className={bandColors[level]} style={{ width: `${(mix[level] / total) * 100}%` }} /> : null,
            )}
          </div>
          <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
            {(["low", "moderate", "high"] as RiskLevel[]).map((level) => (
              <div key={level} className="rounded-2xl bg-slate-50 p-3">
                <dt className="flex items-center justify-center gap-1.5 text-xs font-semibold text-slate-500">
                  <span className={`h-2 w-2 rounded-full ${bandColors[level]}`} />
                  {riskLabel(level)}
                </dt>
                <dd className="mt-1 text-xl font-bold text-slate-950">{mix[level]}</dd>
              </div>
            ))}
          </dl>
        </>
      ) : (
        <p className="mt-4 text-sm text-slate-500">No data yet.</p>
      )}
    </Card>
  );
}

export function patientName(row: { display_name?: string | null; patient_reference_id?: string | null }) {
  return row.display_name || row.patient_reference_id || "Quick assessment (no patient)";
}

function greeting() {
  const hour = new Date().getHours();
  return hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}
