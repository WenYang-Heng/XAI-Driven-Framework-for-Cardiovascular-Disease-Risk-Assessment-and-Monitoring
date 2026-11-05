import { useId } from "react";
import { Button } from "../../../../components/ui/Button";
import { Card } from "../../../../components/ui/Card";
import { MODE_META } from "../../../../components/scheduling/labels";
import type { AppointmentMode } from "../../../../lib/appointments/appointmentsService";
import type { VisitDetails } from "./visitDetails";

const REASON_SUGGESTIONS = [
  "Follow-up on my risk assessment",
  "Blood pressure review",
  "Cholesterol results discussion",
  "Questions about my action plan",
  "New or changing symptoms",
];

const fieldClass =
  "rounded-2xl border border-slate-200 px-4 py-3 font-normal text-slate-950 focus:border-cyan-300 focus:outline-none focus:ring-4 focus:ring-cyan-100";

type VisitDetailsStepProps = {
  modes: AppointmentMode[];
  value: VisitDetails;
  onChange: (value: VisitDetails) => void;
  onContinue: () => void;
};

export function VisitDetailsStep({ modes, value, onChange, onContinue }: VisitDetailsStepProps) {
  const suggestionsId = useId();
  const canContinue = value.reason.trim().length > 0;

  return (
    <Card className="p-5 sm:p-6">
      <form
        className="grid gap-6"
        onSubmit={(event) => {
          event.preventDefault();
          if (canContinue) onContinue();
        }}
      >
        <fieldset>
          <legend className="text-sm font-semibold text-slate-700">Visit type</legend>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {modes.map((mode) => {
              const meta = MODE_META[mode];
              const Icon = meta.icon;
              const checked = value.mode === mode;
              return (
                <label
                  key={mode}
                  className={`flex min-h-11 cursor-pointer items-center gap-3 rounded-2xl border p-4 transition focus-within:ring-4 focus-within:ring-cyan-100 ${
                    checked ? "border-cyan-300 bg-cyan-50 text-cyan-800" : "border-slate-200 text-slate-700 hover:border-cyan-200"
                  }`}
                >
                  <input
                    type="radio"
                    name="visit-mode"
                    value={mode}
                    checked={checked}
                    onChange={() => onChange({ ...value, mode })}
                    className="sr-only"
                  />
                  <Icon aria-hidden="true" className="h-5 w-5" />
                  <span className="font-semibold">{meta.label}</span>
                </label>
              );
            })}
          </div>
        </fieldset>

        <label className="grid gap-2 text-sm font-semibold text-slate-700">
          Reason for visit
          <input
            value={value.reason}
            onChange={(event) => onChange({ ...value, reason: event.target.value })}
            list={suggestionsId}
            maxLength={200}
            required
            className={fieldClass}
            placeholder="e.g. Follow-up on my risk assessment"
          />
          <datalist id={suggestionsId}>
            {REASON_SUGGESTIONS.map((suggestion) => (
              <option key={suggestion} value={suggestion} />
            ))}
          </datalist>
        </label>

        <label className="grid gap-2 text-sm font-semibold text-slate-700">
          Notes for your doctor (optional)
          <textarea
            value={value.patient_notes}
            onChange={(event) => onChange({ ...value, patient_notes: event.target.value })}
            maxLength={1000}
            rows={4}
            className={fieldClass}
            placeholder="Anything you'd like your doctor to know before the session"
          />
          <span className="text-xs font-normal text-slate-500">
            For urgent symptoms such as chest pain, contact emergency services instead of booking.
          </span>
        </label>

        <div className="flex justify-end">
          <Button type="submit" disabled={!canContinue}>
            Continue
          </Button>
        </div>
      </form>
    </Card>
  );
}
