import { useEffect, useState } from "react";
import { addDays, isSameDay } from "date-fns";
import { CalendarX2 } from "lucide-react";
import { Notice } from "../../../components/ui/Notice";
import { updateAppointment, type AppointmentUpdate, type ScheduleAppointment } from "../../../lib/appointments/appointmentsService";
import { AppointmentDrawer } from "./components/AppointmentDrawer";
import { DayView } from "./components/DayView";
import { ScheduleSettingsPanel } from "./components/ScheduleSettingsPanel";
import { ScheduleToolbar } from "./components/ScheduleToolbar";
import { UpNextPanel } from "./components/UpNextPanel";
import { WeekView } from "./components/WeekView";
import { useDoctorSchedule } from "./hooks/useDoctorSchedule";
import { visibleDays, workingRangesForDay, type ScheduleView } from "./timeGrid";

const initialView = (): ScheduleView =>
  typeof window !== "undefined" && window.matchMedia("(min-width: 768px)").matches ? "week" : "day";

export function SchedulePage({ doctorUserId }: { doctorUserId?: string }) {
  if (!doctorUserId) return <Notice tone="warning">Sign in to view your schedule.</Notice>;
  return <ScheduleWorkspace doctorUserId={doctorUserId} />;
}

/** Current time, refreshed every minute so the now-line and countdowns stay accurate. */
function useNow(intervalMs = 60_000) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), intervalMs);
    return () => window.clearInterval(timer);
  }, [intervalMs]);
  return now;
}

function ScheduleWorkspace({ doctorUserId }: { doctorUserId: string }) {
  const [view, setView] = useState<ScheduleView>(initialView);
  const [anchor, setAnchor] = useState(() => new Date());
  const [selected, setSelected] = useState<ScheduleAppointment | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const days = visibleDays(view, anchor);
  const { data, error, loading, refresh } = useDoctorSchedule(doctorUserId, days);
  const now = useNow();

  const step = (direction: 1 | -1) => setAnchor((current) => addDays(current, direction * (view === "week" ? 7 : 1)));

  const update = async (appointment: ScheduleAppointment, change: AppointmentUpdate) => {
    setSelected(await updateAppointment(doctorUserId, appointment.appointment_id, change));
    refresh();
  };

  // Cancelled sessions are hidden; their freed slots can be rebooked and would otherwise overlap.
  const visible = (data?.appointments ?? []).filter((item) => item.status !== "cancelled");
  // The loaded range always includes today (for the Up next panel), so count only the visible days.
  const hasVisibleSessions = visible.some((item) => days.some((day) => isSameDay(new Date(item.starts_at), day)));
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
    <section className="flex min-w-0 flex-col gap-3">
      <h1 className="text-2xl font-bold tracking-tight text-slate-950">Schedule</h1>
      <ScheduleToolbar
        view={view}
        onViewChange={setView}
        days={days}
        onPick={setAnchor}
        onToday={() => setAnchor(new Date())}
        onPrevious={() => step(-1)}
        onNext={() => step(1)}
        onOpenSettings={data ? () => setSettingsOpen(true) : undefined}
      />

      {error ? <Notice tone="danger">{error}</Notice> : null}

      {data && !hasVisibleSessions ? (
        <p className="flex items-center gap-2 rounded-xl border border-dashed border-slate-200 bg-white px-3 py-2 text-sm text-muted motion-safe:animate-fade-in">
          <CalendarX2 aria-hidden="true" className="h-4 w-4 shrink-0 text-slate-400" />
          No sessions booked {view === "week" ? "this week" : "on this day"}. Patients book from their Appointments page.
        </p>
      ) : null}

      {/* Fills the rest of the window; the grid scrolls inside it. The Up next panel joins it on wide screens. */}
      <div className="grid h-[calc(100vh-15.5rem)] min-h-[520px] gap-3 xl:grid-cols-[minmax(0,1fr)_300px]">
        <div className="min-h-0 min-w-0">
          {gridProps ? (
            view === "week" ? <WeekView {...gridProps} /> : <DayView {...gridProps} />
          ) : loading ? (
            <div aria-hidden="true" className="h-full animate-pulse rounded-2xl bg-slate-100" />
          ) : null}
        </div>
        {/* Hugs its content (self-start) but never grows past the grid; a busy day scrolls inside the panel. */}
        <div className="hidden min-h-0 xl:flex xl:max-h-full xl:flex-col xl:self-start">
          {data ? (
            <UpNextPanel appointments={data.appointments} now={now} onSelect={setSelected} />
          ) : loading ? (
            <div aria-hidden="true" className="h-48 animate-pulse rounded-2xl bg-slate-100" />
          ) : null}
        </div>
      </div>
      <p className="text-xs text-muted">Times are shown in your device's time zone.</p>

      <AppointmentDrawer appointment={selected} onClose={() => setSelected(null)} onUpdate={update} />
      {data ? (
        <ScheduleSettingsPanel
          open={settingsOpen}
          onClose={() => setSettingsOpen(false)}
          doctorUserId={doctorUserId}
          data={data}
          onChanged={refresh}
        />
      ) : null}
    </section>
  );
}
