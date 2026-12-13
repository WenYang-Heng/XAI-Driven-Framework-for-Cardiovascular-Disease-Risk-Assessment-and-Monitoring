import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { SimulationPathwayStep, SimulationPoint } from "../simulatorApi";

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
                  ? `${item.name}: ${Math.round(item.level)}%`
                  : `After adding ${item.name.toLowerCase()}: ${Math.round(item.level)}%`;
              return <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 shadow-sm">{text}</div>;
            }}
          />
          <Bar dataKey="base" stackId="w" fill="transparent" isAnimationActive={false} />
          <Bar dataKey="value" stackId="w" radius={[6, 6, 0, 0]} isAnimationActive={false}>
            {data.map((item, index) => (
              <Cell key={index} fill={WATERFALL_COLORS[item.kind]} />
            ))}
            <LabelList dataKey="level" position="top" formatter={(value: unknown) => `${Math.round(Number(value))}%`} style={{ fill: "#334155", fontSize: 11, fontWeight: 700 }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
