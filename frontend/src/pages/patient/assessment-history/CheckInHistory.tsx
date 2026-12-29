import { ArrowDown, ArrowUp, Eye, Trash2 } from "lucide-react";
import { useState } from "react";
import { Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Badge } from "../../../components/ui/Badge";
import { Card, CardHeader } from "../../../components/ui/Card";
import { comparisonKey, isComparable, methodTag, newestKey, TEHRAN_METHOD } from "../risk-explorer/comparison";
import { wholePercent } from "../risk-explorer/scoreCard";
import type { AssessmentHistoryItem } from "./AssessmentHistoryPage";

type CheckInHistoryProps = {
  /** Newest first, as the history API returns them. */
  items: AssessmentHistoryItem[];
  onView: (item: AssessmentHistoryItem) => void;
  onDelete: (item: AssessmentHistoryItem) => void;
};

/**
 * Past assessments, shaped for people who take only a few: a small trend only once there are 3+ comparable
 * results, and a compact list.
 * Only results from the newest method are compared; the others are listed but tagged.
 */
export function CheckInHistory({ items, onView, onDelete }: CheckInHistoryProps) {
  const newest = newestKey(items);
  const comparable = items.filter((item) => isComparable(item, newest) && item.risk_score !== null);

  return (
    <>
      {comparable.length >= 3 ? <TrendChart items={[...comparable].reverse()} /> : null}
      <CheckInList items={items} onView={onView} onDelete={onDelete} />
    </>
  );
}

const BAND_COLORS = { low: "#10b981", moderate: "#f59e0b", high: "#ef4444" };

/** Evenly spaced by check-in (dates as labels): real gaps of months would squash most points together. */
function TrendChart({ items }: { items: AssessmentHistoryItem[] }) {
  // A Tehran category can come from a rule (diabetes: 9%, High), so a point must not sit in a coloured group that says otherwise.
  const showGroups = items[0].prediction_method !== TEHRAN_METHOD;
  const data = items.map((item, index) => ({
    index,
    label: formatShortDate(dateOf(item)),
    risk: wholePercent(Number(item.risk_score)),
    level: levelLabel(item.risk_category),
  }));
  const last = data.length - 1;
  const top = Math.max(30, Math.ceil((Math.max(...data.map((point) => point.risk)) + 5) / 10) * 10);

  return (
    <Card className="p-6">
      <CardHeader title="Your estimate over time" subtitle="Each dot is one check-in." />
      <div className="mt-4 h-52" role="img" aria-label={`Estimate at each check-in: ${data.map((p) => `${p.label} ${p.risk}%`).join(", ")}.`}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ left: 4, right: 24, top: 24, bottom: 4 }}>
            {showGroups ? <ReferenceArea y1={0} y2={10} fill={BAND_COLORS.low} fillOpacity={0.08} ifOverflow="hidden" /> : null}
            {showGroups ? <ReferenceArea y1={10} y2={20} fill={BAND_COLORS.moderate} fillOpacity={0.1} ifOverflow="hidden" /> : null}
            {showGroups ? <ReferenceArea y1={20} y2={top} fill={BAND_COLORS.high} fillOpacity={0.07} ifOverflow="hidden" /> : null}
            <XAxis dataKey="label" padding={{ left: 24, right: 24 }} tickLine={false} axisLine={{ stroke: "#e2e8f0" }} tick={{ fill: "#64748b", fontSize: 12 }} />
            <YAxis domain={[0, top]} ticks={[0, 10, 20]} tickFormatter={(value) => `${value}%`} tickLine={false} axisLine={false} tick={{ fill: "#64748b", fontSize: 12 }} width={40} />
            <Tooltip
              cursor={{ stroke: "#cbd5e1" }}
              formatter={(value, _name, props) => [`${value}% · ${props.payload.level}`, "Estimate"]}
            />
            <Line
              type="linear"
              dataKey="risk"
              stroke="#0891b2"
              strokeWidth={2}
              isAnimationActive={false}
              // Recharts passes `key` inside props: take it out so it is not spread into JSX.
              dot={({ key: _key, ...props }) => <CheckInDot key={props.index} {...props} isLast={props.index === last} />}
              label={({ key: _key, ...props }) => <EndLabel key={props.index} {...props} show={props.index === 0 || props.index === last} />}
              activeDot={{ r: 6 }}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
      {showGroups ? <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs font-medium text-slate-600">
        <BandKey color={BAND_COLORS.low} label="Low: under 10%" />
        <BandKey color={BAND_COLORS.moderate} label="Moderate: 10-20%" />
        <BandKey color={BAND_COLORS.high} label="High: 20% or more" />
      </ul> : null}
    </Card>
  );
}

function BandKey({ color, label }: { color: string; label: string }) {
  return (
    <li className="flex items-center gap-1.5">
      <span aria-hidden="true" className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: color, opacity: 0.55 }} />
      {label}
    </li>
  );
}

function CheckInDot({ cx, cy, isLast }: { cx?: number; cy?: number; isLast: boolean }) {
  if (cx === undefined || cy === undefined) return null;
  return <circle cx={cx} cy={cy} r={isLast ? 6 : 4} fill={isLast ? "#0891b2" : "#ffffff"} stroke="#0891b2" strokeWidth={2} />;
}

function EndLabel({ x, y, value, show }: { x?: number | string; y?: number | string; value?: number | string; show: boolean }) {
  if (!show || x === undefined || y === undefined) return null;
  return (
    <text x={Number(x)} y={Number(y) - 12} textAnchor="middle" fill="#0f172a" fontSize={12} fontWeight={700}>
      {value}%
    </text>
  );
}

function CheckInList({ items, onView, onDelete }: CheckInHistoryProps) {
  const [confirmingId, setConfirmingId] = useState<string | null>(null);
  const newest = newestKey(items);

  return (
    <Card className="p-6">
      <CardHeader title="All check-ins" subtitle="Newest first." />
      <ul className="mt-4 grid gap-2">
        {items.map((item, index) => {
          const tag = methodTag(item, newest);
          const previous = tag || item.risk_score === null ? undefined : items.slice(index + 1).find((other) => isComparable(other, newest) && other.risk_score !== null);
          const percent = comparisonKey(item)
            ? wholePercent(Number(item.risk_score))
            : Math.round(Number(item.risk_score) * 1000) / 10;
          const confirming = confirmingId === item.assessment_id;

          return (
            <li
              key={item.assessment_id}
              className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-2 rounded-2xl border border-slate-200 px-4 py-3 sm:grid-cols-[9rem_1fr_9rem_auto]"
            >
              <div className="min-w-0">
                <p className="text-sm font-semibold text-slate-900">{formatDate(dateOf(item))}</p>
                {index === 0 ? <p className="text-xs font-semibold text-cyan-700">Latest</p> : null}
                {tag ? <p className="text-xs text-slate-500">{tag}</p> : null}
              </div>

              <div className="col-start-1 row-start-2 flex items-center gap-2 sm:col-start-auto sm:row-start-auto">
                {item.risk_score === null ? null : <span className="text-lg font-bold text-slate-950">{percent}%</span>}
                <Badge tone={levelTone(item.risk_category)}>{item.risk_score === null && item.risk_category ? `${levelLabel(item.risk_category)} risk` : levelLabel(item.risk_category)}</Badge>
              </div>

              <div className="col-start-1 row-start-3 text-sm text-slate-500 sm:col-start-auto sm:row-start-auto">
                {previous ? (
                  <ChangeFromPrevious now={wholePercent(Number(item.risk_score))} before={wholePercent(Number(previous.risk_score))} />
                ) : null}
              </div>

              <div className="col-start-2 row-span-3 row-start-1 flex justify-end gap-2 sm:col-start-auto sm:row-span-1 sm:row-start-auto">
                {confirming ? (
                  <>
                    <button
                      type="button"
                      onClick={() => {
                        setConfirmingId(null);
                        onDelete(item);
                      }}
                      className="h-9 rounded-xl bg-red-600 px-3 text-sm font-semibold text-white hover:bg-red-700"
                    >
                      Delete
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmingId(null)}
                      className="h-9 rounded-xl border border-slate-200 px-3 text-sm font-semibold text-slate-600 hover:bg-slate-50"
                    >
                      Cancel
                    </button>
                  </>
                ) : (
                  <>
                    <button
                      type="button"
                      aria-label={`View check-in from ${formatDate(dateOf(item))}`}
                      title="View answers"
                      onClick={() => onView(item)}
                      className="grid h-9 w-9 place-items-center rounded-xl border border-slate-200 text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                    >
                      <Eye aria-hidden="true" className="h-4 w-4" />
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete check-in from ${formatDate(dateOf(item))}`}
                      title="Delete"
                      onClick={() => setConfirmingId(item.assessment_id)}
                      className="grid h-9 w-9 place-items-center rounded-xl border border-slate-200 text-slate-500 hover:border-red-200 hover:bg-red-50 hover:text-red-700"
                    >
                      <Trash2 aria-hidden="true" className="h-4 w-4" />
                    </button>
                  </>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

function ChangeFromPrevious({ now, before }: { now: number; before: number }) {
  if (now === before) return <span>Same as before</span>;
  const Icon = now < before ? ArrowDown : ArrowUp;
  return (
    <span className="inline-flex items-center gap-1">
      <Icon aria-hidden="true" className="h-4 w-4" />
      {now < before ? "Down" : "Up"} from {before}%
    </span>
  );
}

function dateOf(item: AssessmentHistoryItem) {
  return item.assessed_at ?? item.created_at;
}

function levelLabel(level?: string | null) {
  return level === "high" ? "High" : level === "moderate" ? "Moderate" : level === "low" ? "Low" : "Not enough data";
}

function levelTone(level?: string | null): "green" | "amber" | "red" | "slate" {
  return level === "high" ? "red" : level === "moderate" ? "amber" : level === "low" ? "green" : "slate";
}

function formatDate(value?: string) {
  return value ? new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(value)) : "Unknown date";
}

function formatShortDate(value?: string) {
  return value ? new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short" }).format(new Date(value)) : "?";
}
