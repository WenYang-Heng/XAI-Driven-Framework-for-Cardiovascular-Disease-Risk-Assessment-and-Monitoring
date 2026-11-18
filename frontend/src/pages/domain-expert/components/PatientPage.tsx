import type { ReactNode } from 'react';
import { ClipboardPlus } from 'lucide-react';
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { PatientDetail } from '../types';
import { clinicalActionLabels, featureMeta, historyKeys, measurementKeys } from '../constants';
import { formatDate, formatFeatureValue } from '../utils';
import { Badge } from '../../../components/ui/Badge';
import { Button } from '../../../components/ui/Button';
import { Card, CardHeader } from '../../../components/ui/Card';
import { ReviewStatusBadge, RiskPill, SourceTag } from './Shared';

export function PatientPage({
  detail,
  onNewAssessment,
  onOpenAssessment,
  children,
}: {
  detail: PatientDetail;
  /** Left out for an archived patient, who can't be assessed until restored. */
  onNewAssessment?: () => void;
  onOpenAssessment: (resultId: string) => void;
  /** Extra panels shown under the profile (e.g. "since last visit"). */
  children?: ReactNode;
}) {
  const { patient, measurements, assessments } = detail;
  const now = Date.now();
  // Assessments entered in error are listed below but never plotted.
  const current = assessments.filter((row) => !row.entered_in_error_at);
  // Plot the score card's points when every assessment has them; otherwise the estimated risk.
  const byPoints = current.length > 0 && current.every((row) => row.total_points !== null && row.total_points !== undefined);
  const trend = [...current]
    .reverse()
    .map((row) => ({ date: formatDate(row.assessed_at), risk: byPoints ? (row.total_points as number) : Math.round(row.risk_score * 1000) / 10 }));

  return (
    <div className="space-y-6">
      <Card className="p-6">
        <CardHeader title="Medical history" />
        <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {historyKeys.map((key) => {
            const source = patient.history_sources?.[key];
            const days = source?.updated_at ? Math.floor((now - Date.parse(source.updated_at)) / 86_400_000) : null;
            return (
              <div key={key} className="rounded-2xl bg-slate-50 p-4">
                <p className="text-xs font-bold uppercase text-slate-500">{featureMeta[key].label}</p>
                <p className="mt-1 font-semibold text-slate-900">{formatFeatureValue(key, patient[key])}</p>
                <SourceTag source={source?.source} daysOld={days} />
              </div>
            );
          })}
        </div>
      </Card>

      {children}

      <Card className="p-6">
        <CardHeader title="Risk over time" subtitle={byPoints ? "Points score · dashed lines: moderate (7+) and high (10+)" : "Estimated 10-year CVD risk · dashed lines: 10% and 20%"} />
        {trend.length > 1 ? (
          <div className="mt-5 h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={trend} margin={{ left: 0, right: 16, top: 8 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="date" tick={{ fontSize: 12 }} />
                <YAxis
                  unit={byPoints ? "" : "%"}
                  tick={{ fontSize: 12 }}
                  allowDecimals={false}
                  domain={byPoints ? [0, 18] : [0, (max: number) => Math.max(30, Math.ceil(max / 10) * 10)]}
                />
                <Tooltip formatter={(value) => (byPoints ? [`${value} pts`, "Points score"] : [`${value}%`, "Estimated 10-year risk"])} />
                <ReferenceLine y={byPoints ? 7 : 10} stroke="#f59e0b" strokeDasharray="4 4" />
                <ReferenceLine y={byPoints ? 10 : 20} stroke="#ef4444" strokeDasharray="4 4" />
                <Line type="monotone" dataKey="risk" stroke="#0891b2" strokeWidth={3} dot={{ r: 5 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <p className="mt-5 rounded-2xl bg-slate-50 p-4 text-sm text-slate-600">
            {trend.length ? "One assessment so far." : "No assessments yet."}
          </p>
        )}
      </Card>

      <Card className="p-6">
        <CardHeader title="Assessments" />
        {assessments.length ? (
          <div className="mt-5 overflow-x-auto rounded-[18px] border border-slate-200">
            <table className="w-full min-w-[640px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3 font-bold">Date</th>
                  <th className="px-4 py-3 font-bold">Risk</th>
                  <th className="px-4 py-3 font-bold">Review</th>
                  <th className="px-4 py-3 font-bold">Action taken</th>
                  <th className="px-4 py-3 font-bold">Follow-up</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {assessments.map((row) => (
                  <tr
                    key={row.result_id}
                    onClick={() => onOpenAssessment(row.result_id)}
                    title={row.entered_in_error_reason ? `Entered in error: ${row.entered_in_error_reason}` : undefined}
                    className={`cursor-pointer hover:bg-cyan-50/50 ${row.entered_in_error_at ? "opacity-60 [&>td:not(.keep)]:line-through" : ""}`}
                  >
                    <td className="px-4 py-3 text-slate-700">
                      {formatDate(row.assessed_at)}
                      {row.visit_label ? <span className="block text-xs text-slate-500">{row.visit_label}</span> : null}
                    </td>
                    <td className="px-4 py-3"><RiskPill level={row.risk_level} score={row.risk_score} points={row.total_points} /></td>
                    <td className="keep px-4 py-3">
                      {row.entered_in_error_at ? <Badge tone="red">Entered in error</Badge> : <ReviewStatusBadge status={row.review_status} />}
                    </td>
                    <td className="px-4 py-3 text-slate-600">{row.clinical_action ? clinicalActionLabels[row.clinical_action] : "–"}</td>
                    <td className="px-4 py-3 text-slate-600">{formatDate(row.follow_up_on)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="mt-5 flex items-center justify-between rounded-2xl bg-slate-50 p-4 text-sm text-slate-600">
            No assessments yet.
            {onNewAssessment ? <Button onClick={onNewAssessment}><ClipboardPlus className="h-4 w-4" />New assessment</Button> : null}
          </div>
        )}
      </Card>

      <Card className="p-6">
        <CardHeader title="Readings" />
        {measurements.length ? (
          <div className="mt-5 overflow-x-auto rounded-[18px] border border-slate-200">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3 font-bold">Date</th>
                  {measurementKeys.map((key) => (
                    <th key={key} className="px-4 py-3 font-bold">{featureMeta[key].label}</th>
                  ))}
                  <th className="px-4 py-3 font-bold">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {measurements.map((row) => (
                  <tr
                    key={row.measurement_id}
                    title={row.entered_in_error_at ? "Taken for an assessment entered in error; not used for pre-fill" : undefined}
                    className={row.entered_in_error_at ? "opacity-60 [&>td]:line-through" : ""}
                  >
                    <td className="px-4 py-3 text-slate-700">{formatDate(row.measured_at)}</td>
                    {measurementKeys.map((key) => (
                      <td key={key} className="px-4 py-3 text-slate-600">{row[key] ?? "–"}</td>
                    ))}
                    <td className="px-4 py-3 text-xs text-slate-500">{row.source.replace("_", " ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="mt-5 rounded-2xl bg-slate-50 p-4 text-sm text-slate-600">No readings recorded yet.</p>
        )}
      </Card>
    </div>
  );
}
