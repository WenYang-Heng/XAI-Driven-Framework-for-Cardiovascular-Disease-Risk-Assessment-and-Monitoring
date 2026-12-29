import { useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { isSameDay } from 'date-fns';
import { AlertTriangle, ArrowRight, CheckCircle2, ClipboardList, Plus } from 'lucide-react';
import type { Overview, RiskLevel } from '../types';
import { ApiError, clinicianApi } from '../api';
import { reviewsApi, type QueueEntry } from '../reviewsApi';
import { PRIORITY_LABELS } from '../reviews/reviewLabels';
import { useDoctorSchedule } from '../schedule/hooks/useDoctorSchedule';
import { useClinician } from '../ClinicianContext';
import { formatDate, patientName, riskLabel } from '../utils';
import { buildWorklist, reviewedButRising, riseText, type WorklistItem } from '../worklist';
import { formatTime } from '../../../components/scheduling/format';
import { Badge } from '../../../components/ui/Badge';
import { ButtonLink } from '../../../components/ui/Button';
import { Card, CardHeader } from '../../../components/ui/Card';
import { PageHeader, SummaryList } from '../../../components/workspace';
import { ErrorBanner, LoadingCard, RiskPill } from '../components/Shared';

const LEVELS: RiskLevel[] = ["high", "moderate", "low"];
const bandColors: Record<RiskLevel, string> = { low: "bg-emerald-500", moderate: "bg-amber-400", high: "bg-red-500" };
const today = new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });

/** What to do next, with the day's appointments and plans beside it. Totals come last: they inform, they don't ask for anything. */
export function HomePage() {
  const { clinicianId, currentUser } = useClinician();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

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
  return (
    <>
      <PageHeader
        title={`${greeting()}${firstName ? `, ${firstName}` : ""}`}
        subtitle={today.format(new Date())}
        // The menu has this button too, but on a small screen the menu is closed.
        actions={<ButtonLink to="/assessments/new" className="lg:hidden"><Plus className="h-4 w-4" aria-hidden="true" />New assessment</ButtonLink>}
      />
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0 space-y-6">
          {error ? <ErrorBanner message={error.message} details={error.details} />
            : !overview ? <LoadingCard label="Loading your worklist…" />
              : <Worklist overview={overview} />}
        </div>
        <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-1">
          <TodaysAppointments doctorUserId={clinicianId} />
          <PlansToReview />
          {overview?.recent.length ? <PatientsByRisk mix={overview.risk_mix} /> : null}
          {overview?.recent.length ? <ThisMonth counts={overview.counts} /> : null}
        </div>
      </div>
    </>
  );
}

function Worklist({ overview }: { overview: Overview }) {
  const items = buildWorklist(overview);
  const rising = reviewedButRising(overview);
  // The server sends the most pressing results only.
  const more = overview.counts.awaiting_sign_off - overview.needs_review.length;

  if (!overview.recent.length) {
    return (
      <Card className="p-6">
        <CardHeader title="Your worklist" />
        <p className="mt-3 text-sm leading-6 text-slate-600">
          You have no assessments yet. Results to review and follow-ups that are due will be listed here.
        </p>
        <ButtonLink to="/assessments/new" className="mt-5"><ClipboardList className="h-4 w-4" aria-hidden="true" />Run your first assessment</ButtonLink>
      </Card>
    );
  }
  return (
    <>
      <Card>
        <CardHeader
          className="border-b border-slate-200 px-5 py-4"
          title="Your worklist"
          subtitle={items.length ? "Results to review and follow-ups that are due, most pressing first." : undefined}
        />
        {items.length ? (
          <ul className="divide-y divide-slate-100">
            {items.map((item) => <WorklistRow key={item.row.result_id} item={item} />)}
          </ul>
        ) : (
          <p className="flex items-center gap-2 px-5 py-6 text-sm text-slate-700">
            <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" aria-hidden="true" />
            Nothing is waiting for you. Every result is signed off and no follow-up is due in the next two weeks.
          </p>
        )}
        {more > 0 ? (
          <p className="border-t border-slate-200 px-5 py-3 text-sm text-slate-600">
            {more} more {more === 1 ? "result is" : "results are"} waiting for review.{" "}
            <TextLink to="/assessments?status=unreviewed">See all</TextLink>
          </p>
        ) : null}
      </Card>

      {rising.length ? (
        <Card>
          <CardHeader
            className="border-b border-slate-200 px-5 py-4"
            title="Risk went up, already reviewed"
            subtitle="You signed these off and no follow-up is due yet."
          />
          <ul className="divide-y divide-slate-100">
            {rising.map((row) => (
              <li key={row.result_id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3.5">
                <div className="min-w-0">
                  <PatientLink row={row} />
                  <p className="text-sm text-slate-600">{riseText(row)} since the last visit</p>
                </div>
                <RiskPill outcome={row.outcome} level={row.risk_level} score={row.risk_score} safety={row.safety} />
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
    </>
  );
}

function WorklistRow({ item: { row, reasons, action, to } }: { item: WorklistItem }) {
  return (
    <li className="grid gap-x-4 gap-y-3 px-5 py-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center md:grid-cols-[minmax(0,1fr)_10.5rem_8.5rem]">
      <div className="min-w-0 sm:col-span-2 md:col-span-1">
        <p className="flex flex-wrap items-baseline gap-x-2">
          <PatientLink row={row} />
          <span className="text-sm text-slate-600">assessed {formatDate(row.assessed_at)}</span>
        </p>
        <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5 text-sm">
          {reasons.map((reason) => (
            <li key={reason.text} className={`flex items-center gap-1.5 ${reason.urgent ? "font-semibold text-red-700" : "text-slate-700"}`}>
              {reason.urgent ? <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" /> : null}
              {reason.text}
            </li>
          ))}
        </ul>
      </div>
      <div><RiskPill outcome={row.outcome} level={row.risk_level} score={row.risk_score} safety={row.safety} /></div>
      <ButtonLink to={to} variant="secondary" className="w-fit px-3! sm:w-full" aria-label={`${action}: ${patientName(row)}`}>{action}</ButtonLink>
    </li>
  );
}

function PatientLink({ row }: { row: WorklistItem["row"] }) {
  if (!row.patient_case_id) return <span className="font-semibold text-slate-700">{patientName(row)}</span>;
  return <Link to={`/patients/${row.patient_case_id}`} className="font-semibold text-slate-950 hover:text-cyan-700 hover:underline">{patientName(row)}</Link>;
}

function TextLink({ to, children }: { to: string; children: ReactNode }) {
  return <Link to={to} className="font-semibold text-cyan-700 hover:underline">{children}</Link>;
}

/** Small card beside the worklist: a heading, its link, then the content. */
function SideCard({ title, link, children }: { title: string; link?: { to: string; label: string }; children: ReactNode }) {
  return (
    <Card className="p-5">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="font-semibold text-slate-950">{title}</h2>
        {link ? <Link to={link.to} className="shrink-0 text-sm font-semibold text-cyan-700 hover:underline">{link.label}</Link> : null}
      </div>
      {children}
    </Card>
  );
}

const sideNote = "mt-2 text-sm leading-6 text-slate-600";

function TodaysAppointments({ doctorUserId }: { doctorUserId: string }) {
  const [now] = useState(() => new Date());
  const { data, error } = useDoctorSchedule(doctorUserId, [now]);
  const day = (data?.appointments ?? []).filter((item) => item.status !== "cancelled" && isSameDay(new Date(item.starts_at), now));
  const left = day
    .filter((item) => item.status === "scheduled" && new Date(item.ends_at) > now)
    .sort((a, b) => a.starts_at.localeCompare(b.starts_at));
  return (
    <SideCard title="Appointments today" link={{ to: "/schedule", label: "Schedule" }}>
      {error ? <p className={sideNote}>{error}</p>
        : !data ? <p role="status" className={sideNote}>Loading…</p>
          : !left.length ? <p className={sideNote}>{day.length ? "All of today's appointments are done." : "None today."}</p>
            : (
              <ol className="mt-2 divide-y divide-slate-100">
                {left.map((item) => (
                  <li key={item.appointment_id} className="flex gap-3 py-2.5 text-sm">
                    <time dateTime={item.starts_at} className="w-16 shrink-0 tabular-nums text-slate-600">{formatTime(item.starts_at)}</time>
                    <span className="min-w-0">
                      <span className="block font-semibold text-slate-950">{item.patient_name}</span>
                      <span className="block text-slate-600">{item.reason}</span>
                    </span>
                  </li>
                ))}
              </ol>
            )}
    </SideCard>
  );
}

const PLANS_SHOWN = 3;

function PlansToReview() {
  const [plans, setPlans] = useState<QueueEntry[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let current = true;
    reviewsApi
      .queue("not_reviewed")
      .then((rows) => current && setPlans(rows))
      .catch(() => current && setFailed(true));
    return () => {
      current = false;
    };
  }, []);
  return (
    <SideCard title="Action plans to review" link={{ to: "/reviews", label: plans && plans.length > PLANS_SHOWN ? `See all ${plans.length}` : "Plan reviews" }}>
      {failed ? <p className={sideNote}>The plans can't be loaded right now.</p>
        : !plans ? <p role="status" className={sideNote}>Loading…</p>
          : !plans.length ? <p className={sideNote}>None waiting.</p>
            : (
              <ul className="mt-2 divide-y divide-slate-100">
                {plans.slice(0, PLANS_SHOWN).map((plan) => (
                  <li key={plan.action_plan_id}>
                    <Link to={`/reviews/${plan.action_plan_id}`} className="group flex items-center justify-between gap-3 py-2.5 text-sm">
                      <span className="min-w-0 truncate font-semibold text-slate-950 group-hover:text-cyan-700 group-hover:underline">{plan.patient_name}</span>
                      <Badge tone={PRIORITY_LABELS[plan.priority].tone} className="shrink-0">{PRIORITY_LABELS[plan.priority].label}</Badge>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
    </SideCard>
  );
}

/** The latest result of each patient, split by risk category. */
function PatientsByRisk({ mix }: { mix: Overview["risk_mix"] }) {
  const total = LEVELS.reduce((sum, level) => sum + mix[level], 0);
  return (
    <SideCard title="Patients by risk">
      {total ? (
        <>
          <p className="mt-1 text-sm text-slate-600">Latest result of {total === 1 ? "1 patient" : `each of ${total} patients`}</p>
          <div className="mt-3 flex h-2 gap-0.5" aria-hidden="true">
            {LEVELS.map((level) => (mix[level] ? (
              <div key={level} className={`rounded-sm ${bandColors[level]}`} style={{ flexGrow: mix[level] }} />
            ) : null))}
          </div>
          <dl className="mt-3 space-y-1.5 text-sm">
            {LEVELS.map((level) => (
              <div key={level} className="flex items-center gap-2">
                <span className={`h-2.5 w-2.5 rounded-sm ${bandColors[level]}`} aria-hidden="true" />
                <dt className="flex-1 text-slate-700">{riskLabel(level)}</dt>
                <dd className="font-semibold tabular-nums text-slate-950">{mix[level]}</dd>
              </div>
            ))}
          </dl>
        </>
      ) : <p className={sideNote}>No patient has a risk category yet.</p>}
    </SideCard>
  );
}

function ThisMonth({ counts }: { counts: Overview["counts"] }) {
  const change = counts.assessments_this_month - counts.assessments_last_month;
  return (
    <SideCard title="This month">
      <SummaryList
        className="mt-1"
        rows={[
          {
            label: "Assessments",
            value: counts.assessments_this_month,
            note: change ? `${Math.abs(change)} ${change > 0 ? "more" : "fewer"} than last month` : "Same as last month",
          },
          { label: "High-risk results", value: counts.high_risk_this_month },
          { label: "Active patients", value: counts.active_patients },
          ...(counts.without_patient ? [{
            label: "Results without a patient",
            value: (
              <Link to="/assessments?unlinked=1" className="inline-flex items-center gap-1 text-cyan-700 hover:underline">
                {counts.without_patient}<ArrowRight className="h-3.5 w-3.5" aria-hidden="true" /><span className="sr-only">See them</span>
              </Link>
            ),
          }] : []),
        ]}
      />
    </SideCard>
  );
}

function greeting() {
  const hour = new Date().getHours();
  return hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}
