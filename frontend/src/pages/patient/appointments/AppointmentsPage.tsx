import { useEffect, useState } from "react";
import { LiveRegion } from "../../../components/scheduling/LiveRegion";
import { Button } from "../../../components/ui/Button";
import { Notice } from "../../../components/ui/Notice";
import { cancelAppointment, type Appointment } from "../../../lib/appointments/appointmentsService";
import type { AssessmentHistoryItem } from "../assessment-history/AssessmentHistoryPage";
import { AssignedDoctorCard } from "./components/AssignedDoctorCard";
import { BookingWizard, type FollowUpRequest } from "./components/BookingWizard";
import { CancelDialog } from "./components/CancelDialog";
import { FollowUpPrompt, latestAssessment } from "./components/FollowUpPrompt";
import { PastAppointments } from "./components/PastAppointments";
import { UpcomingAppointments } from "./components/UpcomingAppointments";
import { useMyAppointments } from "./hooks/useMyAppointments";

type View =
  | { kind: "overview" }
  | { kind: "book"; followUp?: FollowUpRequest }
  | { kind: "reschedule"; appointment: Appointment };

type AppointmentsPageProps = {
  userId?: string;
  /** Saved risk assessments, used to suggest a follow-up after an elevated estimate. */
  assessments?: AssessmentHistoryItem[];
  /** Called when appointment reminders change, so the Reminders page stays in sync. */
  onRemindersChanged?: () => void;
  /** Opens the booking wizard straight away (e.g. "Book appointment" on an Action Plan safety action). */
  bookingRequest?: FollowUpRequest | null;
  onBookingRequestHandled?: () => void;
};

export function AppointmentsPage({
  userId,
  assessments = [],
  onRemindersChanged,
  bookingRequest,
  onBookingRequestHandled,
}: AppointmentsPageProps) {
  if (!userId) return <Notice tone="warning">Sign in to book and manage appointments.</Notice>;
  return (
    <AppointmentsWorkspace
      userId={userId}
      assessments={assessments}
      onRemindersChanged={onRemindersChanged}
      bookingRequest={bookingRequest}
      onBookingRequestHandled={onBookingRequestHandled}
    />
  );
}

/** Shaped like the appointment cards so the page doesn't jump on load (the doctor card has its own placeholder). */
function OverviewSkeleton() {
  return (
    <div aria-hidden="true">
      <div className="grid content-start gap-3">
        {[0, 1].map((item) => (
          <div key={item} className="flex items-center justify-between gap-4 rounded-[20px] border border-slate-200 bg-white p-5 shadow-[0_1px_2px_rgb(15_23_42/0.05)]">
            <div className="grid flex-1 content-start gap-2.5">
              <div className="h-4 w-20 animate-pulse rounded-full bg-slate-100" />
              <div className="h-5 w-56 animate-pulse rounded-lg bg-slate-100" />
              <div className="h-4 w-44 animate-pulse rounded-lg bg-slate-100" />
            </div>
            <div className="hidden gap-2 sm:flex">
              <div className="h-11 w-32 animate-pulse rounded-2xl bg-slate-100" />
              <div className="h-11 w-24 animate-pulse rounded-2xl bg-slate-100" />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function AppointmentsWorkspace({
  userId,
  assessments,
  onRemindersChanged,
  bookingRequest,
  onBookingRequestHandled,
}: {
  userId: string;
  assessments: AssessmentHistoryItem[];
  onRemindersChanged?: () => void;
  bookingRequest?: FollowUpRequest | null;
  onBookingRequestHandled?: () => void;
}) {
  const { data, error, loading, refresh } = useMyAppointments(userId);
  const [view, setView] = useState<View>({ kind: "overview" });
  const [cancelTarget, setCancelTarget] = useState<Appointment | null>(null);
  const [message, setMessage] = useState("");
  const latest = latestAssessment(assessments);

  // A booking request from another page opens the wizard once the doctor's details have loaded.
  useEffect(() => {
    if (!data || !bookingRequest) return;
    setMessage("");
    setView({ kind: "book", followUp: bookingRequest });
    onBookingRequestHandled?.();
  }, [data, bookingRequest, onBookingRequestHandled]);

  const backToOverview = (note = "") => {
    setView({ kind: "overview" });
    setMessage(note);
    refresh();
  };

  const confirmCancel = async (appointment: Appointment, reason: string) => {
    // server-api removes the appointment's reminders in the same transaction (also when the clinic cancels).
    await cancelAppointment(userId, appointment.appointment_id, reason);
    setCancelTarget(null);
    onRemindersChanged?.();
    backToOverview("Your appointment was cancelled.");
  };

  if (data && view.kind !== "overview") {
    return (
      <BookingWizard
        key={view.kind === "reschedule" ? view.appointment.appointment_id : "new"}
        userId={userId}
        myDoctor={data.myDoctor}
        original={view.kind === "reschedule" ? view.appointment : undefined}
        followUp={view.kind === "book" ? view.followUp : undefined}
        onExit={() => backToOverview()}
        onFinished={() => backToOverview()}
        onRemindersChanged={onRemindersChanged}
      />
    );
  }

  return (
    // Page grid: on small screens title → doctor → content; on large screens the doctor card sits
    // in the top-right corner beside the title and the content column runs down the left.
    <section className="mx-auto grid w-full max-w-6xl items-start gap-6 [grid-template-areas:'header'_'doctor'_'main'] lg:grid-cols-[minmax(0,1fr)_340px] lg:[grid-template-areas:'header_doctor'_'main_doctor'] lg:grid-rows-[auto_1fr]">
      <LiveRegion message={loading ? "Loading appointments" : message} />
      <div className="max-w-3xl [grid-area:header]">
        <h2 className="text-3xl font-bold tracking-tight text-slate-950 md:text-4xl">Appointments</h2>
        <p className="mt-3 text-base leading-7 text-slate-600">
          Book, reschedule or cancel sessions with your assigned doctor.
          {data
            ? ` You can reschedule or cancel online up to ${data.myDoctor.policy.cancel_cutoff_hours} hours before a session.`
            : null}
        </p>
      </div>

      <div className="[grid-area:doctor]">
        {data ? (
          <AssignedDoctorCard
            doctor={data.myDoctor.doctor}
            onBook={() => {
              setMessage("");
              setView({ kind: "book" });
            }}
          />
        ) : loading ? (
          <div aria-hidden="true" className="h-72 animate-pulse rounded-[20px] bg-slate-100" />
        ) : null}
      </div>

      <div className="grid min-w-0 gap-6 [grid-area:main]">
      {message ? <Notice tone="success">{message}</Notice> : null}

      {data && latest && data.upcoming.length === 0 ? (
        <FollowUpPrompt
          key={latest.assessment_id}
          userId={userId}
          assessment={latest}
          doctorName={data.myDoctor.doctor.full_name}
          onBook={(followUp) => {
            setMessage("");
            setView({ kind: "book", followUp });
          }}
        />
      ) : null}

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
        <>
          <UpcomingAppointments
            appointments={data.upcoming}
            doctor={data.myDoctor.doctor}
            cutoffHours={data.myDoctor.policy.cancel_cutoff_hours}
            onReschedule={(appointment) => {
              setMessage("");
              setView({ kind: "reschedule", appointment });
            }}
            onCancel={setCancelTarget}
          />
          <PastAppointments appointments={data.past} />
        </>
      ) : null}
      </div>

      <CancelDialog appointment={cancelTarget} onClose={() => setCancelTarget(null)} onConfirm={confirmCancel} />
    </section>
  );
}
