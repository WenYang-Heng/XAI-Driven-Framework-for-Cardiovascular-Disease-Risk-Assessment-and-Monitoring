import { useCallback, useState } from "react";
import { Button } from "../../../../components/ui/Button";
import { Dialog } from "../../../../components/ui/Dialog";
import type { DoctorScheduleBundle } from "../../../../lib/appointments/appointmentsService";
import { AvailabilityEditor } from "./AvailabilityEditor";
import { ClinicDetailsForm } from "./ClinicDetailsForm";
import { TimeOffManager } from "./TimeOffManager";

type Tab = "hours" | "time-off" | "clinic";

const TABS: { id: Tab; label: string }[] = [
  { id: "hours", label: "Hours" },
  { id: "time-off", label: "Time off" },
  { id: "clinic", label: "Clinic" },
];

type ScheduleSettingsPanelProps = {
  open: boolean;
  onClose: () => void;
  doctorUserId: string;
  data: DoctorScheduleBundle;
  onChanged: () => void;
};

/** Weekly hours, booking rules, time off and clinic details, in one side panel. Each tab stays mounted while the panel is
 * open, so switching tabs keeps unsaved edits; closing with unsaved edits asks first. */
export function ScheduleSettingsPanel({ open, onClose, doctorUserId, data, onChanged }: ScheduleSettingsPanelProps) {
  const [tab, setTab] = useState<Tab>("hours");
  const [dirty, setDirty] = useState<Record<"hours" | "clinic", boolean>>({ hours: false, clinic: false });
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const anyDirty = dirty.hours || dirty.clinic;

  const setHoursDirty = useCallback((value: boolean) => setDirty((current) => ({ ...current, hours: value })), []);
  const setClinicDirty = useCallback((value: boolean) => setDirty((current) => ({ ...current, clinic: value })), []);

  const close = () => {
    setConfirmDiscard(false);
    setDirty({ hours: false, clinic: false });
    setTab("hours");
    onClose();
  };
  const requestClose = () => (anyDirty ? setConfirmDiscard(true) : close());

  return (
    <Dialog
      open={open}
      onClose={requestClose}
      placement="right"
      size="lg"
      title="Hours & time off"
      description="Patients can only book inside these hours. Booked sessions never move automatically."
    >
      <div role="tablist" aria-label="Schedule settings" className="mb-6 flex rounded-xl border border-slate-200 bg-slate-50 p-0.5">
        {TABS.map(({ id, label }) => (
          <button
            key={id}
            type="button"
            role="tab"
            id={`schedule-tab-${id}`}
            aria-selected={tab === id}
            aria-controls={`schedule-panel-${id}`}
            onClick={() => setTab(id)}
            className={`min-h-10 flex-1 rounded-lg px-3 text-sm font-semibold transition focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 ${
              tab === id ? "bg-white text-slate-950 shadow-sm" : "text-slate-500 hover:text-slate-950"
            }`}
          >
            {label}
            {(id === "hours" && dirty.hours) || (id === "clinic" && dirty.clinic) ? (
              <span className="ml-1.5 inline-block h-2 w-2 rounded-full bg-amber-500 align-middle" aria-label="unsaved changes" />
            ) : null}
          </button>
        ))}
      </div>

      {confirmDiscard ? (
        <div role="alert" className="sticky top-0 z-10 mb-6 flex flex-wrap items-center gap-2 rounded-2xl bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <span className="flex-1 font-semibold">Discard unsaved changes?</span>
          <Button type="button" variant="ghost" onClick={() => setConfirmDiscard(false)}>
            Keep editing
          </Button>
          <Button type="button" variant="secondary" onClick={close}>
            Discard
          </Button>
        </div>
      ) : null}

      <div role="tabpanel" id="schedule-panel-hours" aria-labelledby="schedule-tab-hours" hidden={tab !== "hours"}>
        <AvailabilityEditor
          doctorUserId={doctorUserId}
          initial={data.availability}
          timeZone={data.doctor.timezone}
          onSaved={onChanged}
          onDirtyChange={setHoursDirty}
        />
      </div>
      <div role="tabpanel" id="schedule-panel-time-off" aria-labelledby="schedule-tab-time-off" hidden={tab !== "time-off"}>
        <TimeOffManager doctorUserId={doctorUserId} exceptions={data.exceptions} timeZone={data.doctor.timezone} onChanged={onChanged} />
      </div>
      <div role="tabpanel" id="schedule-panel-clinic" aria-labelledby="schedule-tab-clinic" hidden={tab !== "clinic"}>
        <ClinicDetailsForm doctorUserId={doctorUserId} initial={data.doctor} onSaved={onChanged} onDirtyChange={setClinicDirty} />
      </div>
    </Dialog>
  );
}
