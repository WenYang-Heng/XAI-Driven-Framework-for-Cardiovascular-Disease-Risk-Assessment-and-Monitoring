import { useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { Badge } from "../../../components/ui/Badge";
import { Card, CardHeader } from "../../../components/ui/Card";
import { featureMeta } from "../../domain-expert/constants";
import type { FeatureKey } from "../../domain-expert/types";
import { percent } from "../../domain-expert/utils";
import { driftSummary } from "../summaries";
import type { Drift as DriftData, DriftFeature } from "../types";
import { useAdminData } from "../useAdminData";
import { CHART, Choice, Loadable, PERIODS, SummaryNotice, Table, formatDate, legendText } from "./parts";

const statusLabels = {
  stable: ["Similar", "green"], moderate: ["Some difference", "amber"], significant: ["Clearly different", "red"], not_enough_data: ["Too early", "slate"],
} as const;

export function Drift() {
  const [days, setDays] = useState(90);
  const { data, error, reload } = useAdminData<DriftData>(`drift?days=${days}`);
  return (
    <div className="space-y-6">
      <Choice label="Period" value={days} options={PERIODS} onChange={setDays} />
      <Loadable data={data} error={error} onRetry={reload}>
        {(drift) => (
          <>
            <DriftContent data={drift} />
            {drift.current_size ? <InputDetail data={drift} /> : null}
          </>
        )}
      </Loadable>
    </div>
  );
}

function inputLabel(feature: DriftFeature) {
  if (feature.feature === "sex") return "Sex (share male)";
  // "Cigarettes per Day" already says its unit.
  const unit = feature.feature === "cigs_per_day" ? undefined : featureMeta[feature.feature as FeatureKey].unit;
  return unit ? `${feature.label} (${unit})` : feature.label;
}

/** Averages of yes/no inputs are the share who answered yes (for sex, the share who are male). */
function average(feature: DriftFeature, value: number | null) {
  if (value === null) return "–";
  return feature.kind === "binary" ? percent(value) : value.toFixed(feature.feature === "bmi" ? 1 : 0);
}

const range = (feature: DriftFeature) => {
  if (feature.kind === "numeric") return `${average(feature, feature.training_min)}–${average(feature, feature.training_max)}`;
  return feature.training_min === feature.training_max ? `${feature.distribution[feature.training_min].label} only` : "Both";
};

export function DriftContent({ data }: { data: DriftData }) {
  return (
    <div className="space-y-6">
      <SummaryNotice summary={driftSummary(data)} />
      <Card className="p-6">
        <CardHeader
          title="Clinician inputs against the training patients"
          subtitle={`${data.current_size} assessments in the last ${data.days} days, compared with ${data.training_size.toLocaleString("en")} training patients.`}
        />
        <Table label="Input drift" head={["Input", "Training average", "Average here", "Range in training", "Outside that range", "PSI", "Result"]}>
          {data.features.map((feature) => {
            const [label, tone] = statusLabels[feature.status];
            return (
              <tr key={feature.feature}>
                <th scope="row" className="px-4 py-3 font-semibold text-slate-900">{inputLabel(feature)}</th>
                <td className="px-4 py-3">{average(feature, feature.training_mean)}</td>
                <td className="px-4 py-3">{average(feature, feature.current_mean)}</td>
                <td className="px-4 py-3">{range(feature)}</td>
                <td className="px-4 py-3">{feature.outside_training ? <Badge tone="amber">{feature.outside_training}</Badge> : 0}</td>
                <td className="px-4 py-3">{feature.psi?.toFixed(2) ?? "–"}</td>
                <td className="px-4 py-3"><Badge tone={tone} className="whitespace-nowrap">{label}</Badge></td>
              </tr>
            );
          })}
        </Table>
        <p className="mt-4 text-sm leading-6 text-slate-600">
          PSI measures how far a distribution has moved: under {data.psi_moderate.toFixed(2)} is similar, {data.psi_significant.toFixed(2)} or
          more is clearly different. It is only worked out from {data.min_records} assessments, because smaller numbers move by chance.
          A difference does not mean the estimates are wrong. It means the model should be checked on patients like yours.
        </p>
      </Card>
    </div>
  );
}

function InputDetail({ data }: { data: DriftData }) {
  const [name, setName] = useState(data.features[0].feature);
  const feature = data.features.find((item) => item.feature === name)!;
  const weekly = data.trend.map((week) => ({ week: week.week, records: week.records, average: week.means[name] }));
  return (
    <Card className="p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <CardHeader title="Look at one input" />
        <Choice label="Input" value={name} onChange={setName} options={data.features.map((item) => ({ value: item.feature, label: inputLabel(item) }))} />
      </div>
      <div className="mt-5 grid gap-8 lg:grid-cols-2">
        <figure>
          <figcaption className="text-sm font-semibold text-slate-700">Share of patients in each range</figcaption>
          <div className="mt-3 h-64">
            <ResponsiveContainer>
              <BarChart data={feature.distribution} margin={{ left: -10 }} barGap={2}>
                <CartesianGrid vertical={false} stroke={CHART.grid} />
                <XAxis dataKey="label" interval={0} tick={{ fill: CHART.ink, fontSize: 11 }} />
                <YAxis tickFormatter={(value) => percent(value)} tick={{ fill: CHART.ink, fontSize: 12 }} />
                <Tooltip formatter={(value) => percent(Number(value))} />
                <Legend formatter={legendText} />
                <Bar dataKey="current" name="Assessments here" fill={CHART.here} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
                <Bar dataKey="training" name="Training patients" fill={CHART.other} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </figure>
        <figure>
          <figcaption className="text-sm font-semibold text-slate-700">Weekly average (dashed line: training average)</figcaption>
          <div className="mt-3 h-64">
            <ResponsiveContainer>
              <LineChart data={weekly} margin={{ left: -10, right: 12 }}>
                <CartesianGrid vertical={false} stroke={CHART.grid} />
                <XAxis dataKey="week" tickFormatter={formatDate} tick={{ fill: CHART.ink, fontSize: 12 }} />
                <YAxis
                  tickFormatter={(value) => average(feature, value)} tick={{ fill: CHART.ink, fontSize: 12 }}
                  domain={feature.kind === "binary" ? [0, 1] : [(low: number) => Math.floor(Math.min(low, feature.training_mean) * 0.95), (high: number) => Math.ceil(Math.max(high, feature.training_mean) * 1.05)]}
                />
                <Tooltip
                  labelFormatter={(value) => `Week of ${formatDate(String(value))}`}
                  formatter={(value, _name, item) => [`${average(feature, Number(value))} (${item.payload.records} assessments)`, "Average"]}
                />
                <ReferenceLine y={feature.training_mean} stroke={CHART.other} strokeWidth={2} strokeDasharray="6 4" />
                <Line dataKey="average" stroke={CHART.here} strokeWidth={2} dot={{ r: 4 }} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </figure>
      </div>
    </Card>
  );
}
