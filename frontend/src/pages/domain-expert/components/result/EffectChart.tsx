import { Check } from 'lucide-react';
import { effectSentence, type EffectRow, type Effects } from '../../effects';

/** A smaller spread is not stretched to fill the chart, or a tenth of a point would look like a large effect. */
const MIN_SPREAD = 0.04;
const onePlace = (value: number) => (value * 100).toFixed(1);

/** Steps from a typical person to this patient, one row per clinical factor. */
export function EffectChart({ effects }: { effects: Effects }) {
  const { rows, start, end, startLabel } = effects;
  const levels = [start, end, ...rows.map((row) => row.to)];
  const [low, high] = [Math.min(...levels), Math.max(...levels)];
  const spread = Math.max(high - low, MIN_SPREAD);
  const left = (low + high) / 2 - spread * 0.6;
  const at = (value: number) => ((value - left) / (spread * 1.2)) * 100;
  const hasCheck = rows.some((row) => row.check !== null);

  return (
    <>
      <p className="mt-1 max-w-[70ch] text-base leading-7 text-slate-700">{effectSentence(effects)}</p>
      <table className="mt-5 w-full table-fixed border-collapse text-left text-sm">
        <thead className="text-xs text-slate-500">
          <tr>
            <th scope="col" className="w-[38%] pb-2 font-medium sm:w-56 print:w-56">Reading</th>
            <th scope="col" className="pb-2 font-medium">Effect on the estimate</th>
            <th scope="col" className="w-12 pb-2 text-right font-medium">Points</th>
            {hasCheck ? <th scope="col" className="w-16 pb-2 text-center font-medium">LIME</th> : null}
          </tr>
        </thead>
        <tbody>
          <LevelRow label={startLabel} verb="starts" value={`${onePlace(start)}%`} position={at(start)} columns={hasCheck ? 2 : 1} />
          {rows.map((row) => (
            <tr key={row.key}>
              <th scope="row" className="py-1.5 pr-3 align-middle font-normal">
                <span className="block font-medium text-slate-900">{row.label}</span>
                <span className="block text-xs leading-5 text-slate-500">{row.reading}</span>
              </th>
              <td className="relative">
                <EffectBar row={row} from={at(row.from)} to={at(row.to)} />
              </td>
              <td className="text-right font-semibold">{signed(row.value)}</td>
              {hasCheck ? <td className="text-center text-xs text-slate-500"><LimeCheck check={row.check} /></td> : null}
            </tr>
          ))}
          <LevelRow label="This patient" verb="ends" value={`${onePlace(end)}%`} position={at(end)} columns={hasCheck ? 2 : 1} strong />
        </tbody>
      </table>
      <p className="mt-3 max-w-[80ch] text-sm leading-6 text-slate-600">
        These points explain the model&apos;s estimate. They do not show how much treatment would lower the risk.
        {hasCheck ? " LIME is a second explanation method: a tick means it points the same way." : ""}
      </p>
    </>
  );
}

/** The first and last level of the chart. On a phone there is no room beside the line, so the value moves to the right. */
function LevelRow({ label, verb, value, position, columns, strong = false }: {
  label: string;
  verb: string;
  value: string;
  position: number;
  columns: number;
  strong?: boolean;
}) {
  const labelOnRight = position <= 50;
  return (
    <tr className={strong ? "border-t border-slate-300" : undefined}>
      <th scope="row" className={`h-10 pr-3 ${strong ? "font-semibold" : "font-medium"}`}>{label}</th>
      <td className="relative">
        <span className="absolute inset-y-0 border-l-2 border-dashed border-slate-400" style={{ left: `${position}%` }} />
        <span
          className={`absolute top-2.5 whitespace-nowrap max-sm:hidden print:block ${strong ? "font-semibold" : "text-slate-600"}`}
          style={labelOnRight ? { left: `calc(${position}% + 10px)` } : { right: `calc(${100 - position}% + 10px)` }}
        >
          {verb} at {value}
        </span>
      </td>
      <td colSpan={columns} className={strong ? "font-semibold" : "text-slate-600"}>
        <span className="whitespace-nowrap sm:hidden print:hidden">{verb} at {value}</span>
      </td>
    </tr>
  );
}

function EffectBar({ row, from, to }: { row: EffectRow; from: number; to: number }) {
  const raises = to >= from;
  const color = row.key === "small" ? "bg-slate-400" : raises ? "rounded-r bg-red-600" : "rounded-l bg-cyan-600";
  return (
    <span
      title={`${row.label}: ${onePlace(row.from)}% to ${onePlace(row.to)}%`}
      className={`absolute top-1/2 h-4 min-w-0.5 -translate-y-1/2 ${color}`}
      style={{ left: `${Math.min(from, to)}%`, width: `${Math.abs(to - from)}%` }}
    />
  );
}

function LimeCheck({ check }: { check: EffectRow["check"] }) {
  if (check === "agrees") {
    return <Check role="img" aria-label="LIME agrees" className="mx-auto h-5 w-5 text-slate-900" />;
  }
  return check === "differs"
    ? <span className="font-semibold text-amber-800" title="LIME points the other way for this factor">differs</span>
    : <span title="The effect is under half a point in at least one method">too small</span>;
}

/** One decimal with a sign; a true minus sign lines up with the plus. */
function signed(value: number) {
  const points = onePlace(Math.abs(value));
  return points === "0.0" ? "0" : `${value > 0 ? "+" : "−"}${points}`;
}
