import type { ReactNode } from "react";
import { CalendarPlus, CheckCircle2, Clock, FileText, Loader2, MessageSquareText, Send, Stethoscope } from "lucide-react";
import { formatDate } from "../../../components/scheduling/format";
import { Button } from "../../../components/ui/Button";
import type { PlanReview } from "./types";

const date = (value: string | null) => (value ? formatDate(new Date(value)) : null);

/** "Dr. Aminah" from a profile name that may or may not already carry the title; null when unknown. */
export function doctorTitle(name: string | null | undefined) {
  const value = (name ?? "").trim();
  if (!value || value.toLowerCase() === "your doctor") return null;
  return /^dr\.?\s/i.test(value) ? value : `Dr. ${value}`;
}

/** Icon and colours for each review state, shared by the patient's plan header and the clinician's review screen. */
export const REVIEW_CHIP_STYLES = {
  draft: { icon: FileText, tone: "bg-slate-100 text-slate-700 ring-slate-200" },
  waiting: { icon: Clock, tone: "bg-cyan-50 text-cyan-800 ring-cyan-200" },
  reviewed: { icon: CheckCircle2, tone: "bg-emerald-50 text-emerald-800 ring-emerald-200" },
  changed: { icon: FileText, tone: "bg-amber-50 text-amber-900 ring-amber-200" },
  visit: { icon: Stethoscope, tone: "bg-violet-50 text-violet-800 ring-violet-200" },
} as const;

export type ReviewChipKind = keyof typeof REVIEW_CHIP_STYLES;

/** A review-state pill: icon + text in the state's colours. */
export function ReviewChip({ kind, children }: { kind: ReviewChipKind; children: ReactNode }) {
  const { icon: Icon, tone } = REVIEW_CHIP_STYLES[kind];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ${tone}`}>
      <Icon aria-hidden="true" className="h-3.5 w-3.5" />
      {children}
    </span>
  );
}

const QUIET_TEXT: Record<ReviewChipKind, string> = {
  draft: "text-slate-500",
  waiting: "text-cyan-800",
  reviewed: "text-emerald-700",
  changed: "text-amber-800",
  visit: "text-violet-700",
};

type ReviewDisplay = { kind: ReviewChipKind; text: string; action: "ask" | "ask_again" | "book" | null };

/** What the patient should read about the review, and the one next step they can take (if any). */
export function describeReview(review: PlanReview): ReviewDisplay {
  const reviewer = doctorTitle(review.reviewedBy) ?? "your doctor";
  const on = review.reviewedAt ? ` · ${date(review.reviewedAt)}` : "";
  if (review.status === "please_book_visit") return { kind: "visit", text: `Your doctor would like to see you${on}`, action: "book" };
  if (review.status !== "not_reviewed" && review.modifiedSinceReview) {
    return { kind: "changed", text: `You changed this plan after ${reviewer}'s review`, action: "ask_again" };
  }
  if (review.status !== "not_reviewed") {
    return { kind: "reviewed", text: `Reviewed by ${reviewer}${on}${review.status === "reviewed_with_changes" ? " · with changes" : ""}`, action: null };
  }
  if (review.requestedAt) return { kind: "waiting", text: `Waiting for your doctor's review · asked ${date(review.requestedAt)}`, action: null };
  return { kind: "draft", text: "Draft · Not yet reviewed by a doctor", action: "ask" };
}

/** Quiet status text (icon + words, no pill) for the plan header's top row. */
export function ReviewStatusText({ review }: { review: PlanReview }) {
  const { kind, text } = describeReview(review);
  const Icon = REVIEW_CHIP_STYLES[kind].icon;
  return (
    <span className={`inline-flex items-center gap-1.5 text-xs font-medium ${QUIET_TEXT[kind]}`}>
      <Icon aria-hidden="true" className="h-3.5 w-3.5" />
      {text}
    </span>
  );
}

/** The review's next step as the header's one primary button: ask for a review, ask again, or book the visit. */
export function ReviewActionButton({
  review,
  busy,
  onRequestReview,
  onBookVisit,
}: {
  review: PlanReview;
  busy: boolean;
  onRequestReview: () => void;
  onBookVisit?: () => void;
}) {
  const { action } = describeReview(review);
  if (action === "book") {
    return onBookVisit ? (
      <Button onClick={onBookVisit}>
        <CalendarPlus aria-hidden="true" className="h-4 w-4" />
        Book appointment
      </Button>
    ) : null;
  }
  if (!action) return null;
  return (
    <Button onClick={onRequestReview} disabled={busy}>
      {busy ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> : <Send aria-hidden="true" className="h-4 w-4" />}
      {action === "ask" ? "Ask my doctor to review" : "Ask for another review"}
    </Button>
  );
}

/**
 * Notes from the doctor, docked as an inset footer at the bottom of the plan header card. Renders nothing when
 * there is no note (so no stray divider). Each note has one label, so a standing note is never mistaken for a
 * finished review.
 */
export function DoctorNotesFooter({ review }: { review: PlanReview | null }) {
  if (!review || (!review.noteToPatient && !review.doctorNote)) return null;
  const reviewer = doctorTitle(review.reviewedBy) ?? "your doctor";
  const notes = [
    review.noteToPatient
      ? { key: "review", label: `Review note from ${reviewer}`, when: review.reviewedAt ? date(review.reviewedAt) : null, text: review.noteToPatient }
      : null,
    review.doctorNote ? { key: "standing", label: "Ongoing advice from your doctor", when: null, text: review.doctorNote } : null,
  ].filter((note): note is NonNullable<typeof note> => note !== null);

  return (
    <div className="space-y-2 border-t border-slate-100 bg-slate-50/70 px-5 py-4 sm:px-6" aria-label="Notes from your doctor" role="group">
      {notes.map((note) => (
        <div key={note.key}>
          <h3 className="flex flex-wrap items-center gap-x-2 text-sm font-semibold text-slate-900">
            <MessageSquareText aria-hidden="true" className="h-4 w-4 text-slate-500" />
            {note.label}
            {note.when ? <span className="font-normal text-slate-500">· {note.when}</span> : null}
          </h3>
          <p className="mt-0.5 whitespace-pre-line text-sm leading-6 text-slate-700">{note.text}</p>
        </div>
      ))}
    </div>
  );
}
