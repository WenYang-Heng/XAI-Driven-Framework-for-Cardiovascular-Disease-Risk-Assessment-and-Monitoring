import { useState } from "react";
import { Button } from "../../../../components/ui/Button";
import { Card, CardHeader } from "../../../../components/ui/Card";
import { Notice } from "../../../../components/ui/Notice";
import {
  errorMessage,
  previewAvailabilityChange,
  saveAvailabilitySettings,
  type AvailabilitySettings,
  type AvailabilitySettingsInput,
  type ScheduleAppointment,
} from "../../../../lib/appointments/appointmentsService";
import { BookingRulesFields } from "./BookingRulesFields";
import { ConflictList } from "./ConflictList";
import { WeekdayHoursEditor } from "./WeekdayHoursEditor";

type AvailabilityEditorProps = {
  doctorUserId: string;
  initial: AvailabilitySettings;
  timeZone: string;
  onSaved: () => void;
};

function toInput({ settings, rules }: AvailabilitySettings): AvailabilitySettingsInput {
  const { doctor_id: _doctorId, ...editable } = settings;
  return {
    settings: editable,
    rules: rules.map(({ weekday, start_time, end_time }) => ({ weekday, start_time, end_time })),
  };
}

/** Weekly hours and booking rules. Changes affect future slots only; booked sessions are never moved. */
export function AvailabilityEditor({ doctorUserId, initial, timeZone, onSaved }: AvailabilityEditorProps) {
  const [draft, setDraft] = useState(() => toInput(initial));
  const [conflicts, setConflicts] = useState<ScheduleAppointment[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const hasInvalidRange = draft.rules.some((rule) => rule.start_time >= rule.end_time);

  const edit = (next: AvailabilitySettingsInput) => {
    setDraft(next);
    setSaved(false);
    setConflicts(null);
  };

  const save = async (confirmed: boolean) => {
    setBusy(true);
    setError(null);
    try {
      if (!confirmed) {
        const affected = await previewAvailabilityChange(doctorUserId, { rules: draft.rules });
        if (affected.length > 0) {
          setConflicts(affected);
          return;
        }
      }
      await saveAvailabilitySettings(doctorUserId, draft);
      setConflicts(null);
      setSaved(true);
      onSaved();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="grid gap-6 p-5 sm:p-6">
      <CardHeader
        title="Weekly hours"
        subtitle={`Times are in the clinic's time zone (${timeZone}). Changes apply to future bookings only.`}
      />
      <WeekdayHoursEditor rules={draft.rules} onChange={(rules) => edit({ ...draft, rules })} />

      <div className="grid gap-4 border-t border-slate-100 pt-6">
        <h3 className="font-semibold text-slate-950">Booking rules</h3>
        <BookingRulesFields settings={draft.settings} onChange={(settings) => edit({ ...draft, settings })} />
      </div>

      {conflicts ? (
        <ConflictList
          conflicts={conflicts}
          busy={busy}
          confirmLabel="Save anyway"
          onConfirm={() => save(true)}
          onCancel={() => setConflicts(null)}
        />
      ) : null}

      <div aria-live="polite">
        {error ? <Notice tone="danger">{error}</Notice> : null}
        {saved ? <Notice tone="success">Availability saved. New hours apply to patient bookings straight away.</Notice> : null}
      </div>

      {conflicts ? null : (
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => save(false)} disabled={busy || hasInvalidRange}>
            {busy ? "Saving…" : "Save availability"}
          </Button>
          <Button variant="secondary" onClick={() => edit(toInput(initial))} disabled={busy}>
            Discard changes
          </Button>
        </div>
      )}
    </Card>
  );
}
