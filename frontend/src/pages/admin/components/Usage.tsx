import { useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, CardHeader } from "../../../components/ui/Card";
import type { Overview, RiskCounts } from "../types";
import { tabPath } from "../tabs";
import { useAdminData } from "../useAdminData";
import { CHART, Choice, Loadable, PERIODS, Stats, Table, formatDate, legendText } from "./parts";

export function Usage() {
  const [days, setDays] = useState(30);
  const { data, error, reload } = useAdminData<Overview>(`overview?days=${days}`);
  return (
    <div className="space-y-6">
      <Choice label="Period" value={days} options={PERIODS} onChange={setDays} />
      <Loadable data={data} error={error} onRetry={reload}>{(usage) => <UsageContent data={usage} logLink />}</Loadable>
    </div>
  );
}

/** `logLink`: left out of the printed report, where a link leads nowhere. */
export function UsageContent({ data, logLink = false }: { data: Overview; logLink?: boolean }) {
  const total = data.clinician.total + data.patient.total;
  return (
    <div className="space-y-6">
      <Stats
        items={[
          { label: "Clinician assessments", value: data.clinician.total },
          { label: "Patient check-ins", value: data.patient.total },
          { label: "People who used it", value: data.active_users, detail: "Ran at least one assessment" },
          {
            label: "Risk estimates that failed", value: data.failed_runs,
            detail: data.failed_runs && logLink
              ? <Link to={`${tabPath("activity")}&status=failed`} className="font-semibold text-cyan-700 underline underline-offset-2 hover:text-cyan-900">See why in the log</Link>
              : "No estimate could be given",
          },
        ]}
      />

      <Card className="p-6 print:break-inside-avoid">
        <CardHeader title="Assessments per day" />
        {total ? (
          <div className="mt-5 h-72">
            <ResponsiveContainer>
              <BarChart data={data.daily} margin={{ left: -20 }}>
                <CartesianGrid vertical={false} stroke={CHART.grid} />
                <XAxis dataKey="day" tickFormatter={formatDate} minTickGap={24} tick={{ fill: CHART.ink, fontSize: 12 }} />
                <YAxis allowDecimals={false} tick={{ fill: CHART.ink, fontSize: 12 }} />
                <Tooltip labelFormatter={(value) => formatDate(String(value))} />
                <Legend formatter={legendText} />
                <Bar dataKey="clinician" name="Clinician assessments" stackId="day" fill={CHART.here} stroke="#fff" maxBarSize={24} isAnimationActive={false} />
                <Bar dataKey="patient" name="Patient check-ins" stackId="day" fill={CHART.other} stroke="#fff" maxBarSize={24} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : <p className="mt-4 text-sm text-slate-600">No assessments in the last {data.days} days.</p>}
      </Card>

      <Card className="p-6">
        <CardHeader title="Risk results" subtitle="Clinicians and patients use different models, so their results are counted separately." />
        <Table label="Risk results" head={["", "Low (under 10%)", "Moderate (10–20%)", "High (20% or more)", "Total"]}>
          <RiskRow label="Clinician assessments" counts={data.clinician} />
          <RiskRow label="Patient check-ins" counts={data.patient} />
        </Table>
      </Card>
    </div>
  );
}

function RiskRow({ label, counts }: { label: string; counts: RiskCounts }) {
  return (
    <tr>
      <th scope="row" className="px-4 py-3 font-semibold text-slate-900">{label}</th>
      {(["low", "moderate", "high"] as const).map((level) => (
        <td key={level} className="px-4 py-3">
          {counts[level]}
          {counts.total ? <span className="text-slate-500"> ({Math.round((counts[level] / counts.total) * 100)}%)</span> : null}
        </td>
      ))}
      <td className="px-4 py-3 font-semibold text-slate-900">{counts.total}</td>
    </tr>
  );
}
