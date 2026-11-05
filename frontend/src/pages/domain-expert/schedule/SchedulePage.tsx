import { useState } from "react";
import { addDays, isToday } from "date-fns";
import { DemoDataControls } from "../../../components/scheduling/DemoDataControls";
import { Notice } from "../../../components/ui/Notice";
import { updateAppointment, type AppointmentUpdate, type ScheduleAppointment } from "../../../lib/appointments/appointmentsService";
import { AppointmentDrawer } from "./components/AppointmentDrawer";
import { AvailabilityEditor } from "./components/AvailabilityEditor";
import { DayView } from "./components/DayView";
import { ScheduleToolbar } from "./components/ScheduleToolbar";
import { TimeOffManager } from "./components/TimeOffManager";
import { TodayAgenda } from "./components/TodayAgenda";
import { WeekView } from "./components/WeekView";
import { useDoctorSchedule } from "./hooks/useDoctorSchedule";
import { rangeLabel, visibleDays, workingRangesForDay, type ScheduleView } from "./timeGrid";

type Section = "calendar" | "hours" | "timeoff";

const SECTIONS: { id: Section; label: string }[] = [
  { id: "calendar", label: "Calendar" },
  { id: "hours", label: "Weekly hours" },
  { id: "timeoff", label: "Time off" },
];

const initialView = (): ScheduleView =>
  typeof window !== "undefined" && window.matchMedia("(min-width: 768px)").matches ? "week" : "day";

export function SchedulePage({ doctorUserId }: { doctorUserId?: string }) {
  if (!doctorUserId) return <Notice tone="warning">Sign in to view your schedule.</Notice>;
  return <ScheduleWorkspace doctorUserId={doctorUserId} />;
}

function ScheduleWorkspace({ doctorUserId }: { doctorUserId: string }) {
  const [section, setSection] = useState<Section>("calendar");
  const [view, setView] = useState<ScheduleView>(initialView);
  const [anchor, setAnchor] = useState(() => new Date());
  const [showCancelled, setShowCancelled] = useState(false);
  const [selected, setSelected] = useState<ScheduleAppointment | null>(null);
  const [editorKey, setEditorKey] = useState(0);
  const days = visibleDays(view, anchor);
  const { data, error, loading, refresh } = useDoctorSchedule(doctorUserId, days);
  const now = new Date();

  const step = (direction: 1 | -1) => setAnchor((current) => addDays(current, direction * (view === "week" ? 7 : 1)));

  const update = async (appointment: ScheduleAppointment, change: AppointmentUpdate) => {
    setSelected(await updateAppointment(doctorUserId, appointment.appointment_id, change));
    refresh();
  };

  const visible = (data?.appointments ?? []).filter((item) => showCancelled || item.status !== "cancelled");
  const gridProps = data
    ? {
        days,
        appointments: visible,
        workingRanges: days.map((day) =>
          workingRangesForDay(day, data.availability.rules, data.exceptions, data.doctor.timezone),
        ),
        now,
        onSelect: setSelected,
      }
    : null;

  return (
    <section className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="group" aria-label="Schedule sections" className="flex flex-wrap gap-1 rounded-2xl bg-slate-100 p-1">
          {SECTIONS.map((item) => (
            <button
              key={item.id}
              type="button"
              aria-pressed={section === item.id}
              onClick={() => setSection(item.id)}
              className={`min-h-11 rounded-xl px-4 text-sm font-semibold transition focus:outline-none focus:ring-4 focus:ring-cyan-100 ${
                section === item.id ? "bg-white text-cyan-700 shadow-sm" : "text-slate-600 hover:text-slate-950"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
        <DemoDataControls
          onReset={() => {
            setSelected(null);
            setEditorKey((value) => value + 1);
            refresh();
          }}
        />
      </div>

      {error ? <Notice tone="danger">{error}</Notice> : null}
      {loading ? <div aria-hidden="true" className="h-96 animate-pulse rounded-[22px] bg-slate-100" /> : null}

      {data && gridProps && section === "calendar" ? (
        <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
          <div className="grid min-w-0 gap-4">
            <ScheduleToolbar
              view={view}
              onViewChange={setView}
              label={rangeLabel(view, days)}
              onToday={() => setAnchor(new Date())}
              onPrevious={() => step(-1)}
              onNext={() => step(1)}
            />
            <label className="flex min-h-11 items-center gap-3 text-sm text-slate-600">
              <input type="checkbox" checked={showCancelled} onChange={(event) => setShowCancelled(event.target.checked)} className="h-5 w-5 accent-cyan-600" />
              Show cancelled sessions
            </label>
            {view === "week" ? <WeekView {...gridProps} /> : <DayView {...gridProps} />}
            <p className="text-xs text-slate-500">Shaded areas are your working hours. Times are shown in your device's time zone.</p>
          </div>
          <TodayAgenda
            appointments={data.appointments.filter((item) => isToday(new Date(item.starts_at)) && item.status !== "cancelled")}
            now={now}
            onSelect={setSelected}
          />
        </div>
      ) : null}

      {data && section === "hours" ? (
        <AvailabilityEditor
          key={editorKey}
          doctorUserId={doctorUserId}
          initial={data.availability}
          timeZone={data.doctor.timezone}
          onSaved={refresh}
        />
      ) : null}

      {data && section === "timeoff" ? (
        <TimeOffManager doctorUserId={doctorUserId} exceptions={data.exceptions} timeZone={data.doctor.timezone} onChanged={refresh} />
      ) : null}

      <AppointmentDrawer appointment={selected} onClose={() => setSelected(null)} onUpdate={update} />
    </section>
  );
}
