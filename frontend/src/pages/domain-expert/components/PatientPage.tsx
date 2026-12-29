import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ClipboardPlus } from 'lucide-react';
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { AssessmentListItem, PatientDetail } from '../types';
import { clinicalActionLabels, featureMeta, framinghamOnly, historyKeys, measurementKeys, sourceLabels } from '../constants';
import { ageLabel, formatDate, formatFeatureValue, riskPercent } from '../utils';
import { isLabKey } from '../../../lib/labUnits';
import { Badge } from '../../../components/ui/Badge';
import { Button, ButtonLink } from '../../../components/ui/Button';
import { Card, CardHeader } from '../../../components/ui/Card';
import { DataTable, LinkRow, SummaryList } from '../../../components/workspace';
import { ReviewStatusBadge, RiskPill } from './Shared';

/** The patient's record: where they stand now, how they got there, then every assessment and reading. */
export function PatientPage({
  detail,
  onNewAssessment,
  children,
}: {
  detail: PatientDetail;
  /** Left out for an archived patient, who can't be assessed until restored. */
  onNewAssessment?: () => void;
  /** Extra panels shown under the latest result (e.g. "since last visit"). */
  children?: ReactNode;
}) {
  const { assessments, measurements } = detail;
  const latest = assessments.find((row) => !row.entered_in_error_at);
  return (
    <div className="space-y-6">
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0 space-y-6">
          {latest ? <LatestResult latest={latest} /> : (
            <Card className="p-6">
              <CardHeader title="Latest result" />
              <p className="mt-3 text-sm text-slate-600">No assessments yet.</p>
              {onNewAssessment ? <Button className="mt-4" onClick={onNewAssessment}><ClipboardPlus className="h-4 w-4" aria-hidden="true" />New assessment</Button> : null}
            </Card>
          )}
          {children}
          {latest ? <RiskOverTime assessments={assessments} /> : null}
        </div>
        <MedicalHistory patient={detail.patient} />
      </div>
      {assessments.length ? <Assessments rows={assessments} /> : null}
      <Readings rows={measurements} />
    </div>
  );
}

function LatestResult({ latest }: { latest: AssessmentListItem }) {
  const done = latest.review_status === "signed_off";
  return (
    <Card className="flex flex-wrap items-center justify-between gap-4 p-6">
      <div>
        <h2 className="text-lg font-semibold text-slate-950">Latest result</h2>
        <p className="mt-1 text-sm text-slate-600">Assessed {formatDate(latest.assessed_at)}</p>
        <p className="mt-3 flex flex-wrap gap-2">
          <RiskPill outcome={latest.outcome} level={latest.risk_level} score={latest.risk_score} safety={latest.safety} />
          <ReviewStatusBadge status={latest.review_status} />
        </p>
        {latest.clinical_action ? <p className="mt-3 text-sm text-slate-700">Action taken: {clinicalActionLabels[latest.clinical_action]}</p> : null}
      </div>
      <ButtonLink to={`/assessments/${latest.result_id}`} variant={done ? "secondary" : "primary"}>
        {done ? "Open result" : latest.review_status === "draft" ? "Finish review" : "Review result"}
      </ButtonLink>
    </Card>
  );
}

function RiskOverTime({ assessments }: { assessments: AssessmentListItem[] }) {
  // Assessments entered in error, or whose score does not apply, are listed below but never plotted.
  const current = assessments.filter((row) => !row.entered_in_error_at && row.outcome === "cvd_10y" && row.safety?.score_applies !== false);
  // Two models can place the same patient differently, so only the latest one's results form a line.
  const sameModel = current.filter((row) => row.model_name === current[0].model_name);
  const otherModel = current.length - sameModel.length;
  const trend = [...sameModel]
    .reverse()
    .map((row) => ({ date: formatDate(row.assessed_at), risk: row.risk_score * 100 }));
  const top = Math.max(30, Math.ceil(Math.max(0, ...trend.map((point) => point.risk)) / 10) * 10);

  return (
    <Card className="p-6">
      <CardHeader title="Risk over time" subtitle="Estimated 10-year CVD risk. Moderate starts at 10% and high at 20%." />
      {trend.length > 1 ? (
        <div className="mt-5 h-64">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={trend} margin={{ left: -8, right: 68, top: 8 }}>
              <CartesianGrid stroke="#e2e8f0" vertical={false} />
              <XAxis dataKey="date" tick={{ fontSize: 12, fill: "#475569" }} tickLine={false} axisLine={{ stroke: "#cbd5e1" }} padding={{ left: 24, right: 24 }} />
              <YAxis
                unit="%"
                tick={{ fontSize: 12, fill: "#475569" }}
                tickLine={false}
                axisLine={false}
                domain={[0, top]}
                ticks={Array.from({ length: top / 10 + 1 }, (_, index) => index * 10)}
                interval={top > 60 ? 1 : 0}
              />
              <Tooltip formatter={(value) => [riskPercent(Number(value) / 100), "Estimated 10-year risk"]} />
              <ReferenceLine y={10} stroke="#d97706" label={{ value: "Moderate", position: "right", fontSize: 12, fill: "#475569" }} />
              <ReferenceLine y={20} stroke="#dc2626" label={{ value: "High", position: "right", fontSize: 12, fill: "#475569" }} />
              <Line type="linear" dataKey="risk" stroke="#0891b2" strokeWidth={2} dot={{ r: 4, fill: "#0891b2", stroke: "#fff", strokeWidth: 2 }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <p className="mt-3 text-sm text-slate-600">
          {trend.length ? `One ${otherModel ? "assessment with this model" : "assessment"} so far. A line is drawn from the second.` : "No comparable 10-year CVD assessments yet."}
        </p>
      )}
      {otherModel ? (
        <p className="mt-3 text-sm text-slate-600">
          {otherModel} earlier assessment{otherModel === 1 ? "" : "s"} used a different model and {otherModel === 1 ? "is" : "are"} not plotted.
        </p>
      ) : null}
    </Card>
  );
}

function MedicalHistory({ patient }: { patient: PatientDetail["patient"] }) {
  const now = Date.now();
  const facts = historyKeys.filter((key) => !framinghamOnly.includes(key) || patient[key] != null).map((key) => {
    const source = patient.history_sources?.[key];
    const days = source?.updated_at ? Math.floor((now - Date.parse(source.updated_at)) / 86_400_000) : null;
    const age = ageLabel(days);
    return { key, note: source ? `${sourceLabels[source.source]}${age ? `, ${age}` : ""}` : null };
  });
  const recorded = facts.filter((fact) => fact.note);
  // Usually the whole history was taken at once, so where it came from is said once.
  const shared = recorded.length > 1 && recorded.every((fact) => fact.note === recorded[0].note) ? recorded[0].note : null;
  return (
    <Card className="p-5">
      <h2 className="font-semibold text-slate-950">Medical history</h2>
      {shared ? <p className="mt-1 text-sm text-slate-600">{shared}</p> : null}
      <SummaryList
        className="mt-1"
        rows={facts.map(({ key, note }) => ({
          label: featureMeta[key].label,
          value: formatFeatureValue(key, patient[key]),
          note: shared ? undefined : note,
        }))}
      />
    </Card>
  );
}

function Assessments({ rows }: { rows: AssessmentListItem[] }) {
  return (
    <section>
      <h2 className="mb-3 text-lg font-semibold text-slate-950">Assessments</h2>
      <DataTable label="Assessments" head={["Date", "Risk", "Review", "Action taken", "Follow-up"]}>
        {rows.map((row) => (
          <LinkRow
            key={row.result_id}
            to={`/assessments/${row.result_id}`}
            title={row.entered_in_error_reason ? `Entered in error: ${row.entered_in_error_reason}` : undefined}
            className={row.entered_in_error_at ? "opacity-60 [&>td:not(.keep)]:line-through" : ""}
          >
            <td className="px-4 py-3">
              <Link to={`/assessments/${row.result_id}`} className="font-semibold text-slate-950 hover:text-cyan-700 hover:underline">{formatDate(row.assessed_at)}</Link>
              {row.visit_label ? <span className="block text-xs text-slate-600">{row.visit_label}</span> : null}
            </td>
            <td className="px-4 py-3"><RiskPill outcome={row.outcome} level={row.risk_level} score={row.risk_score} safety={row.safety} /></td>
            <td className="keep px-4 py-3">
              {row.entered_in_error_at ? <Badge tone="red">Entered in error</Badge> : <ReviewStatusBadge status={row.review_status} />}
            </td>
            <td className="px-4 py-3">{row.clinical_action ? clinicalActionLabels[row.clinical_action] : "–"}</td>
            <td className="px-4 py-3">{formatDate(row.follow_up_on)}</td>
          </LinkRow>
        ))}
      </DataTable>
    </section>
  );
}

const readingSources = { clinician: "Clinician", lab: "Lab", self_reported: "Self-reported", imported: "Imported" };

function Readings({ rows }: { rows: PatientDetail["measurements"] }) {
  const columns = measurementKeys.filter((key) => !framinghamOnly.includes(key) || rows.some((row) => row[key] != null));
  return (
    <section>
      <h2 className="mb-3 text-lg font-semibold text-slate-950">Readings</h2>
      {rows.length ? (
        <DataTable label="Readings" head={["Date", ...columns.map((key) => featureMeta[key].label), "Source"]}>
          {rows.map((row) => (
            <tr
              key={row.measurement_id}
              title={row.entered_in_error_at ? "Taken for an assessment entered in error; not used for pre-fill" : undefined}
              className={row.entered_in_error_at ? "opacity-60 [&>td]:line-through" : ""}
            >
              <td className="whitespace-nowrap px-4 py-3">{formatDate(row.measured_at)}</td>
              {columns.map((key) => (
                <td key={key} className="whitespace-nowrap px-4 py-3 tabular-nums">{isLabKey(key) && row[key] != null ? formatFeatureValue(key, row[key]) : row[key] ?? "–"}</td>
              ))}
              <td className="px-4 py-3">{readingSources[row.source] ?? row.source}</td>
            </tr>
          ))}
        </DataTable>
      ) : <p className="text-sm text-slate-600">No readings recorded yet.</p>}
    </section>
  );
}
