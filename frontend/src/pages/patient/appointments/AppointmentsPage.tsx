import { useState } from "react";
import { DemoDataControls } from "../../../components/scheduling/DemoDataControls";
import { LiveRegion } from "../../../components/scheduling/LiveRegion";
import { Button } from "../../../components/ui/Button";
import { Notice } from "../../../components/ui/Notice";
import { cancelAppointment, type Appointment } from "../../../lib/appointments/appointmentsService";
import { AssignedDoctorCard } from "./components/AssignedDoctorCard";
import { BookingWizard } from "./components/BookingWizard";
import { CancelDialog } from "./components/CancelDialog";
import { PastAppointments } from "./components/PastAppointments";
import { UpcomingAppointments } from "./components/UpcomingAppointments";
import { useMyAppointments } from "./hooks/useMyAppointments";

type View = { kind: "overview" } | { kind: "book" } | { kind: "reschedule"; appointment: Appointment };

type AppointmentsPageProps = {
  userId?: string;
  fullName?: string;
};

export function AppointmentsPage({ userId, fullName }: AppointmentsPageProps) {
  if (!userId) return <Notice tone="warning">Sign in to book and manage appointments.</Notice>;
  return <AppointmentsWorkspace userId={userId} fullName={fullName} />;
}

function OverviewSkeleton() {
  return (
    <div aria-hidden="true" className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div className="h-72 animate-pulse rounded-[22px] bg-slate-100" />
      <div className="h-64 animate-pulse rounded-[22px] bg-slate-100" />
    </div>
  );
}

function AppointmentsWorkspace({ userId, fullName }: { userId: string; fullName?: string }) {
  const { data, error, loading, refresh } = useMyAppointments(userId);
  const [view, setView] = useState<View>({ kind: "overview" });
  const [cancelTarget, setCancelTarget] = useState<Appointment | null>(null);
  const [message, setMessage] = useState("");

  const backToOverview = (note = "") => {
    setView({ kind: "overview" });
    setMessage(note);
    refresh();
  };

  const confirmCancel = async (appointment: Appointment, reason: string) => {
    await cancelAppointment(userId, appointment.appointment_id, reason);
    setCancelTarget(null);
    backToOverview("Your appointment was cancelled.");
  };

  if (data && view.kind !== "overview") {
    return (
      <BookingWizard
        key={view.kind === "reschedule" ? view.appointment.appointment_id : "new"}
        userId={userId}
        fullName={fullName}
        myDoctor={data.myDoctor}
        original={view.kind === "reschedule" ? view.appointment : undefined}
        onExit={() => backToOverview()}
        onFinished={() => backToOverview()}
      />
    );
  }

  return (
    <section className="mx-auto grid w-full max-w-6xl gap-6">
      <LiveRegion message={loading ? "Loading appointments" : message} />
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-3xl">
          <p className="text-sm font-semibold text-cyan-700">Care team</p>
          <h2 className="mt-2 text-3xl font-bold tracking-tight text-slate-950 md:text-4xl">Appointments</h2>
          <p className="mt-3 text-base leading-7 text-slate-600">
            Book, reschedule or cancel sessions with your assigned doctor.
          </p>
        </div>
        <DemoDataControls onReset={() => backToOverview("Demo data was reset.")} />
      </div>

      {message ? <Notice tone="success">{message}</Notice> : null}

      {error ? (
        <Notice tone="danger">
          {error}{" "}
          <Button variant="ghost" onClick={refresh} className="ml-1">
            Try again
          </Button>
        </Notice>
      ) : null}

      {loading ? <OverviewSkeleton /> : null}

      {data ? (
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
          <div className="grid min-w-0 gap-6">
            <UpcomingAppointments
              appointments={data.upcoming}
              cancelCutoffHours={data.myDoctor.policy.cancel_cutoff_hours}
              onBook={() => {
                setMessage("");
                setView({ kind: "book" });
              }}
              onReschedule={(appointment) => {
                setMessage("");
                setView({ kind: "reschedule", appointment });
              }}
              onCancel={setCancelTarget}
            />
            <PastAppointments appointments={data.past} />
          </div>
          <AssignedDoctorCard doctor={data.myDoctor.doctor} />
        </div>
      ) : null}

      <CancelDialog appointment={cancelTarget} onClose={() => setCancelTarget(null)} onConfirm={confirmCancel} />
    </section>
  );
}
