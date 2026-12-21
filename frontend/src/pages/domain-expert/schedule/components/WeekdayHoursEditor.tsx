import { Plus, Trash2 } from "lucide-react";
import type { AvailabilityRuleInput, Weekday } from "../../../../lib/appointments/appointmentsService";

export const WEEKDAY_ORDER: { day: Weekday; label: string }[] = [
  { day: 1, label: "Monday" },
  { day: 2, label: "Tuesday" },
  { day: 3, label: "Wednesday" },
  { day: 4, label: "Thursday" },
  { day: 5, label: "Friday" },
  { day: 6, label: "Saturday" },
  { day: 0, label: "Sunday" },
];

const timeInput =
  "min-h-11 rounded-xl border border-slate-200 px-3 text-sm text-slate-950 focus:border-cyan-300 focus:outline-none focus:ring-4 focus:ring-cyan-100 aria-[invalid=true]:border-red-300";

type WeekdayHoursEditorProps = {
  rules: AvailabilityRuleInput[];
  onChange: (rules: AvailabilityRuleInput[]) => void;
};

export function WeekdayHoursEditor({ rules, onChange }: WeekdayHoursEditorProps) {
  const update = (target: AvailabilityRuleInput, patch: Partial<AvailabilityRuleInput>) =>
    onChange(rules.map((rule) => (rule === target ? { ...rule, ...patch } : rule)));

  return (
    <div className="grid divide-y divide-slate-100">
      {WEEKDAY_ORDER.map(({ day, label }) => {
        const dayRules = rules.filter((rule) => rule.weekday === day);
        return (
          <fieldset key={day} className="grid gap-3 py-4 sm:grid-cols-[120px_1fr] sm:items-start">
            <legend className="sr-only">{label} hours</legend>
            <p aria-hidden="true" className="pt-2.5 text-sm font-semibold text-slate-950">
              {label}
            </p>
            <div className="grid gap-2">
              {dayRules.length === 0 ? <p className="pt-2.5 text-sm text-slate-400">Unavailable</p> : null}
              {dayRules.map((rule, index) => {
                const invalid = rule.start_time >= rule.end_time;
                return (
                  <div key={index} className="flex flex-wrap items-center gap-2">
                    <input
                      type="time"
                      step={900}
                      value={rule.start_time}
                      aria-label={`${label} range ${index + 1} start`}
                      aria-invalid={invalid}
                      onChange={(event) => update(rule, { start_time: event.target.value })}
                      className={timeInput}
                    />
                    <span aria-hidden="true" className="text-slate-400">
                      –
                    </span>
                    <input
                      type="time"
                      step={900}
                      value={rule.end_time}
                      aria-label={`${label} range ${index + 1} end`}
                      aria-invalid={invalid}
                      onChange={(event) => update(rule, { end_time: event.target.value })}
                      className={timeInput}
                    />
                    <button
                      type="button"
                      aria-label={`Remove ${label} range ${index + 1}`}
                      onClick={() => onChange(rules.filter((item) => item !== rule))}
                      className="grid h-11 w-11 place-items-center rounded-xl text-slate-400 transition hover:bg-red-50 hover:text-red-600 focus:outline-none focus:ring-4 focus:ring-cyan-100"
                    >
                      <Trash2 aria-hidden="true" className="h-4 w-4" />
                    </button>
                    {invalid ? <span className="text-xs text-red-600">Start must be before end</span> : null}
                  </div>
                );
              })}
              <button
                type="button"
                onClick={() => onChange([...rules, { weekday: day, start_time: "09:00", end_time: "12:00" }])}
                className="inline-flex min-h-11 items-center gap-1.5 justify-self-start rounded-xl px-2 text-sm font-semibold text-cyan-700 transition hover:bg-cyan-50 focus:outline-none focus:ring-4 focus:ring-cyan-100"
              >
                <Plus aria-hidden="true" className="h-4 w-4" />
                Add hours<span className="sr-only"> on {label}</span>
              </button>
            </div>
          </fieldset>
        );
      })}
    </div>
  );
}
