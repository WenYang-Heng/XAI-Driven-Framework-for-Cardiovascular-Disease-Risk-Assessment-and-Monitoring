import type { ReactNode } from "react";
import { Button } from "../../../../components/ui/Button";
import { Card } from "../../../../components/ui/Card";
import { formatLongDate, formatShortDate, formatTime, formatTimeRange } from "../../../../components/scheduling/format";
import { MODE_META } from "../../../../components/scheduling/labels";
import type { Appointment, MyDoctor, Slot } from "../../../../lib/appointments/appointmentsService";
import type { VisitDetails } from "./visitDetails";

type SummaryAction = { label: string; onClick: () => void; disabled: boolean };

type BookingSummaryProps = {
  myDoctor: MyDoctor;
  details: VisitDetails;
  slot: Slot | null;
  original?: Appointment;
  /** Shown in the card on desktop and in a fixed bottom bar on mobile. */
  action?: SummaryAction;
};

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-0.5">
      <dt className="text-xs font-semibold uppercase tracking-wide text-slate-400">{label}</dt>
      <dd className="text-sm font-medium text-slate-800">{children}</dd>
    </div>
  );
}

export function BookingSummary({ myDoctor, details, slot, original, action }: BookingSummaryProps) {
  const { doctor, policy } = myDoctor;

  return (
    <>
      <Card className="hidden p-6 lg:sticky lg:top-6 lg:block">
        <h3 className="text-lg font-semibold text-slate-950">Booking summary</h3>
        <dl className="mt-5 grid gap-4">
          <Row label="Doctor">
            {doctor.full_name}
            <span className="block text-slate-500">{doctor.specialty}</span>
          </Row>
          <Row label="Clinic">
            {doctor.clinic_name}
            <span className="block text-slate-500">{doctor.clinic_address}</span>
          </Row>
          <Row label="Visit type">{MODE_META[details.mode].label}</Row>
          {details.reason.trim() ? <Row label="Reason">{details.reason.trim()}</Row> : null}
          {original ? (
            <Row label="Current booking">
              {formatLongDate(original.starts_at)}, {formatTime(original.starts_at)}
            </Row>
          ) : null}
          <Row label={original ? "New date and time" : "Date and time"}>
            {slot ? (
              <>
                {formatLongDate(slot.starts_at)}
                <span className="block text-slate-500">{formatTimeRange(slot.starts_at, slot.ends_at)}</span>
              </>
            ) : (
              <span className="text-slate-400">Not selected yet</span>
            )}
          </Row>
          <Row label="Duration">{policy.slot_minutes} minutes</Row>
        </dl>
        {action ? (
          <Button className="mt-6 w-full" onClick={action.onClick} disabled={action.disabled}>
            {action.label}
          </Button>
        ) : null}
      </Card>

      {action ? (
        // Right padding keeps the Continue button clear of the floating chatbot launcher (bottom-right, 56px).
        <div className="fixed inset-x-0 bottom-0 z-40 border-t border-slate-200 bg-white/95 py-3 pl-4 pr-20 backdrop-blur lg:hidden">
          <div className="mx-auto flex max-w-xl items-center justify-between gap-3">
            <p className="min-w-0 text-sm">
              {slot ? (
                <>
                  <span className="block font-semibold text-slate-950">{formatShortDate(slot.starts_at)}</span>
                  <span className="text-slate-500">{formatTime(slot.starts_at)}</span>
                </>
              ) : (
                <span className="text-slate-500">Select a time</span>
              )}
            </p>
            <Button onClick={action.onClick} disabled={action.disabled} className="shrink-0">
              {action.label}
            </Button>
          </div>
        </div>
      ) : null}
    </>
  );
}
