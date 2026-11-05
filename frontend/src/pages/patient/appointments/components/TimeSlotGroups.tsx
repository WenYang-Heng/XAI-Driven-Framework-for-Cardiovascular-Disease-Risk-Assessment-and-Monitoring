import { Moon, Sun, Sunrise, type LucideIcon } from "lucide-react";
import { dayPart, formatTime, type DayPart } from "../../../../components/scheduling/format";
import type { Slot } from "../../../../lib/appointments/appointmentsService";

const GROUPS: { part: DayPart; label: string; icon: LucideIcon }[] = [
  { part: "morning", label: "Morning", icon: Sunrise },
  { part: "afternoon", label: "Afternoon", icon: Sun },
  { part: "evening", label: "Evening", icon: Moon },
];

type TimeSlotGroupsProps = {
  slots: Slot[];
  selected: Slot | null;
  onSelect: (slot: Slot) => void;
};

export function TimeSlotGroups({ slots, selected, onSelect }: TimeSlotGroupsProps) {
  return (
    <div className="grid gap-5">
      {GROUPS.map(({ part, label, icon: Icon }) => {
        const group = slots.filter((slot) => dayPart(slot.starts_at) === part);
        if (group.length === 0) return null;
        return (
          <div key={part} role="group" aria-label={`${label} times`}>
            <p className="flex items-center gap-2 text-sm font-semibold text-slate-700">
              <Icon aria-hidden="true" className="h-4 w-4 text-slate-400" />
              {label}
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              {group.map((slot) => {
                const isSelected = selected?.starts_at === slot.starts_at;
                return (
                  <button
                    key={slot.starts_at}
                    type="button"
                    aria-pressed={isSelected}
                    onClick={() => onSelect(slot)}
                    className={`min-h-11 min-w-24 rounded-full px-4 text-sm font-semibold transition focus:outline-none focus:ring-4 focus:ring-cyan-100 ${
                      isSelected
                        ? "bg-cyan-600 text-white shadow-lg shadow-cyan-600/20"
                        : "border border-slate-200 bg-white text-slate-700 hover:border-cyan-300 hover:text-cyan-700"
                    }`}
                  >
                    {formatTime(slot.starts_at)}
                  </button>
                );
              })}
            </div>
          </div>
        );
      })}
    </div>
  );
}
