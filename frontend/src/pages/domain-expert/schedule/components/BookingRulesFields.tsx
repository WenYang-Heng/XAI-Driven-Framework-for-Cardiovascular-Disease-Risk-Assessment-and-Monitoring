import type { ScheduleSettings } from "../../../../lib/appointments/appointmentsService";

type EditableSettings = Omit<ScheduleSettings, "doctor_id">;

const FIELDS: { key: keyof EditableSettings; label: string; options: { value: number; label: string }[] }[] = [
  {
    key: "slot_minutes",
    label: "Session length",
    options: [15, 20, 30, 45, 60].map((value) => ({ value, label: `${value} minutes` })),
  },
  {
    key: "buffer_minutes",
    label: "Break between sessions",
    options: [0, 5, 10, 15, 30].map((value) => ({ value, label: value ? `${value} minutes` : "None" })),
  },
  {
    key: "min_notice_minutes",
    label: "Minimum booking notice",
    options: [
      { value: 0, label: "None" },
      { value: 60, label: "1 hour" },
      { value: 120, label: "2 hours" },
      { value: 240, label: "4 hours" },
      { value: 1440, label: "1 day" },
      { value: 2880, label: "2 days" },
    ],
  },
  {
    key: "booking_window_days",
    label: "Patients can book up to",
    options: [14, 30, 60, 90].map((value) => ({ value, label: `${value} days ahead` })),
  },
  {
    key: "cancel_cutoff_hours",
    label: "Online changes close",
    options: [0, 12, 24, 48].map((value) => ({ value, label: value ? `${value} hours before` : "Any time" })),
  },
];

type BookingRulesFieldsProps = {
  settings: EditableSettings;
  onChange: (settings: EditableSettings) => void;
};

export function BookingRulesFields({ settings, onChange }: BookingRulesFieldsProps) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {FIELDS.map((field) => {
        const options = field.options.some((option) => option.value === settings[field.key])
          ? field.options
          : [...field.options, { value: settings[field.key], label: String(settings[field.key]) }];
        return (
          <label key={field.key} className="grid gap-2 text-sm font-semibold text-slate-700">
            {field.label}
            <select
              value={settings[field.key]}
              onChange={(event) => onChange({ ...settings, [field.key]: Number(event.target.value) })}
              className="min-h-11 rounded-xl border border-slate-200 bg-white px-3 font-normal text-slate-950 focus:border-cyan-300 focus:outline-none focus:ring-4 focus:ring-cyan-100"
            >
              {options.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
        );
      })}
    </div>
  );
}
