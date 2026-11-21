import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { SimulationContribution, SimulationPathwayStep, SimulationPoint } from "../simulatorApi";

type WaterfallDatum = {
  name: string;
  base: number;
  value: number;
  level: number;
  kind: "total" | "down" | "up" | "flat";
};

const WATERFALL_COLORS: Record<WaterfallDatum["kind"], string> = {
  total: "#0e7490",
  down: "#10b981",
  up: "#f87171",
  flat: "#cbd5e1",
};

/**
 * Best-first pathway as a waterfall: each bar is the estimate after adding that change on top of
 * the earlier ones. Every level is re-scored by the model, so steps show the real combined effect.
 */
export function PathwayChart({
  baseline,
  scenario,
  pathway,
}: {
  baseline: SimulationPoint;
  scenario: SimulationPoint;
  pathway: SimulationPathwayStep[];
}) {
  const data: WaterfallDatum[] = [
    { name: "Now", base: 0, value: baseline.risk_percentage, level: baseline.risk_percentage, kind: "total" },
  ];
  let previous = baseline.risk_percentage;
  for (const step of pathway) {
    const level = step.risk_percentage;
    const kind = level < previous ? "down" : level > previous ? "up" : "flat";
    data.push({
      name: step.label,
      base: Math.min(previous, level),
      // Keep a sliver visible for no-change steps so the bar still appears.
      value: Math.max(Math.abs(level - previous), 0.4),
      level,
      kind,
    });
    previous = level;
  }
  data.push({ name: "Projected", base: 0, value: scenario.risk_percentage, level: scenario.risk_percentage, kind: "total" });

  const top = Math.min(100, Math.ceil((Math.max(...data.map((item) => item.base + item.value)) + 8) / 10) * 10);

  return (
    <div className="h-64">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 20, right: 8, left: 0, bottom: 4 }}>
          <CartesianGrid stroke="#e2e8f0" strokeDasharray="4 4" vertical={false} />
          <XAxis dataKey="name" interval={0} tick={{ fill: "#475569", fontSize: 11 }} tickLine={false} />
          <YAxis domain={[0, top]} tickFormatter={(value) => `${value}%`} tick={{ fill: "#64748b", fontSize: 11 }} width={44} />
          <Tooltip
            cursor={{ fill: "#f1f5f9" }}
            content={({ active, payload }) => {
              const item = payload?.[0]?.payload as WaterfallDatum | undefined;
              if (!active || !item) return null;
              const text =
                item.kind === "total"
                  ? `${item.name}: ${item.level}%`
                  : `After adding ${item.name.toLowerCase()}: ${item.level}%`;
              return <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 shadow-sm">{text}</div>;
            }}
          />
          <Bar dataKey="base" stackId="w" fill="transparent" isAnimationActive={false} />
          <Bar dataKey="value" stackId="w" radius={[6, 6, 0, 0]} isAnimationActive={false}>
            {data.map((item, index) => (
              <Cell key={index} fill={WATERFALL_COLORS[item.kind]} />
            ))}
            <LabelList dataKey="level" position="top" formatter={(value: unknown) => `${value}%`} style={{ fill: "#334155", fontSize: 11, fontWeight: 700 }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/**
 * Signed per-factor contributions (SHAP) for current vs projected values. Bars right of zero push
 * the estimate up; bars left of zero pull it down. Units are model output units, so only relative
 * size and direction are meaningful, which is why the axis has no numbers.
 */
export function ContributionChart({ contributions }: { contributions: SimulationContribution[] }) {
  const data = contributions.map((item) => ({ ...item, label: shortLabel(item.label) }));
  const extent = Math.max(...data.flatMap((item) => [Math.abs(item.baseline), Math.abs(item.scenario)]), 0.001) * 1.1;

  return (
    <div className="grid gap-2">
      <div style={{ height: Math.max(220, data.length * 38) }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} layout="vertical" margin={{ top: 4, right: 12, left: 4, bottom: 4 }} barGap={2}>
            <CartesianGrid stroke="#e2e8f0" strokeDasharray="4 4" horizontal={false} />
            <XAxis type="number" domain={[-extent, extent]} tick={false} axisLine={false} />
            <YAxis type="category" dataKey="label" width={104} tick={{ fill: "#475569", fontSize: 11 }} tickLine={false} />
            <ReferenceLine x={0} stroke="#94a3b8" />
            <Tooltip
              cursor={{ fill: "#f8fafc" }}
              content={({ active, payload }) => {
                const item = payload?.[0]?.payload as (SimulationContribution & { label: string }) | undefined;
                if (!active || !item) return null;
                return (
                  <div className="grid gap-0.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700 shadow-sm">
                    <strong>{item.label}</strong>
                    <span>Now: {direction(item.baseline)}</span>
                    <span>Projected: {direction(item.scenario)}</span>
                  </div>
                );
              }}
            />
            <Bar dataKey="baseline" name="Now" fill="#cbd5e1" radius={3} isAnimationActive={false} />
            <Bar dataKey="scenario" name="Projected" fill="#0891b2" radius={3} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div className="flex items-center justify-between gap-3 pl-[108px] text-[11px] font-semibold text-slate-500">
        <span>← Lowers the estimate</span>
        <span>Raises the estimate →</span>
      </div>
      <div className="flex flex-wrap gap-4 text-xs text-slate-500">
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-4 rounded-sm bg-slate-300" />Now</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-4 rounded-sm bg-cyan-600" />Projected</span>
      </div>
    </div>
  );
}

function direction(value: number) {
  if (Math.abs(value) < 1e-4) return "no effect";
  return value > 0 ? "raises the estimate" : "lowers the estimate";
}

function shortLabel(label: string) {
  const labels: Record<string, string> = {
    "Weight category / BMI": "Weight / BMI",
    "Cholesterol level": "Cholesterol",
    "Blood sugar level": "Blood sugar",
    "Smoking status": "Smoking",
    "Physical activity": "Activity",
    "Alcohol intake": "Alcohol",
  };
  return labels[label] ?? label;
}
