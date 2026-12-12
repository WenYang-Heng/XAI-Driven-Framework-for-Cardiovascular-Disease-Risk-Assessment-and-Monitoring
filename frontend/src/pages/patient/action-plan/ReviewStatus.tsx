import type { ReactNode } from "react";
import { CalendarPlus, CheckCircle2, Clock, FileText, Loader2, MessageSquareText, Send, Stethoscope } from "lucide-react";
import { formatDate } from "../../../components/scheduling/format";
import { Button } from "../../../components/ui/Button";
import { SURFACE } from "../../../components/ui/surface";
import type { PlanReview } from "./types";

const date = (value: string | null) => (value ? formatDate(new Date(value)) : null);

/**
 * Where the plan is in the doctor's review, in one line, with the next step the patient can take:
 * ask for a review, wait, see who reviewed it, or book the visit the doctor asked for.
 */
export function ReviewStatusLine({
  review,
  busy,
  error,
  onRequestReview,
  onBookVisit,
}: {
  review: PlanReview;
  busy: boolean;
  error: string | null;
  onRequestReview: () => void;
  onBookVisit?: () => void;
}) {
  const reviewer = review.reviewedBy ?? "your doctor";
  const reviewed = review.status !== "not_reviewed";
  const waiting = review.status === "not_reviewed" && Boolean(review.requestedAt);

  let chip: { icon: typeof Clock; text: string; tone: string };
  let action: ReactNode = null;
  const askButton = (label: string) => (
    <Button variant="secondary" onClick={onRequestReview} disabled={busy} className="min-h-9! px-3! py-1!">
      {busy ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> : <Send aria-hidden="true" className="h-4 w-4" />}
      {label}
    </Button>
  );

  if (review.status === "please_book_visit") {
    chip = { icon: Stethoscope, text: `Your doctor would like to see you${review.reviewedAt ? ` · ${date(review.reviewedAt)}` : ""}`, tone: "bg-violet-50 text-violet-800 ring-violet-200" };
    action = onBookVisit ? (
      <Button onClick={onBookVisit} className="min-h-9! px-3! py-1!">
        <CalendarPlus aria-hidden="true" className="h-4 w-4" />
        Book appointment
      </Button>
    ) : null;
  } else if (reviewed && review.modifiedSinceReview) {
    chip = { icon: FileText, text: `You changed this plan after ${reviewer}'s review`, tone: "bg-amber-50 text-amber-900 ring-amber-200" };
    action = askButton("Ask for another review");
  } else if (reviewed) {
    chip = {
      icon: CheckCircle2,
      text: `Reviewed by ${reviewer}${review.reviewedAt ? ` · ${date(review.reviewedAt)}` : ""}${review.status === "reviewed_with_changes" ? " · with changes" : ""}`,
      tone: "bg-emerald-50 text-emerald-800 ring-emerald-200",
    };
  } else if (waiting) {
    chip = { icon: Clock, text: `Waiting for your doctor's review · asked ${date(review.requestedAt)}`, tone: "bg-cyan-50 text-cyan-800 ring-cyan-200" };
  } else {
    chip = { icon: FileText, text: "Draft · Not yet reviewed by a doctor", tone: "bg-slate-100 text-slate-700 ring-slate-200" };
    action = askButton("Ask my doctor to review");
  }

  const Icon = chip.icon;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ${chip.tone}`}>
        <Icon aria-hidden="true" className="h-3.5 w-3.5" />
        {chip.text}
      </span>
      {action}
      {error ? (
        <span role="alert" className="w-full text-xs font-medium text-red-700">
          {error}
        </span>
      ) : null}
    </div>
  );
}

/** The doctor's note from the latest review and their standing note; shown only when there is one. */
export function DoctorNoteCard({ review }: { review: PlanReview | null }) {
  if (!review || (!review.noteToPatient && !review.doctorNote)) return null;
  return (
    <section className={`${SURFACE} p-5 sm:p-6`} aria-labelledby="doctor-note-title">
      <h3 id="doctor-note-title" className="flex items-center gap-2 font-bold tracking-tight text-slate-950">
        <MessageSquareText aria-hidden="true" className="h-5 w-5 text-cyan-700" />
        From your doctor
      </h3>
      <div className="mt-3 grid gap-3 text-sm leading-6 text-slate-700">
        {review.noteToPatient ? (
          <div>
            <p className="text-xs font-semibold text-slate-500">
              Note on this plan{review.reviewedBy ? ` · ${review.reviewedBy}` : ""}
              {review.reviewedAt ? ` · ${date(review.reviewedAt)}` : ""}
            </p>
            <p className="mt-0.5 whitespace-pre-line">{review.noteToPatient}</p>
          </div>
        ) : null}
        {review.doctorNote ? (
          <div>
            <p className="text-xs font-semibold text-slate-500">General advice</p>
            <p className="mt-0.5 whitespace-pre-line">{review.doctorNote}</p>
          </div>
        ) : null}
      </div>
    </section>
  );
}
