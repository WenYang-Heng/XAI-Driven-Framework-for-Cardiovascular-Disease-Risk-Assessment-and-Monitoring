import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { Dialog } from "../../../components/ui/Dialog";
import { reviewsApi, ReviewApiError, type ReviewDetail } from "../reviewsApi";
import { IssueList, TextArea } from "./fields";

type Choice = "looks_good" | "book_visit";

/**
 * Two choices for the doctor. "Looks good" is saved as reviewed_with_changes when any action was edited, added or
 * removed since the last review, otherwise as reviewed; "Ask patient to book a visit" is please_book_visit.
 */
export function FinishReviewDialog({
  open,
  planId,
  hasChanges,
  onClose,
  onReviewed,
}: {
  open: boolean;
  planId: string;
  hasChanges: boolean;
  onClose: () => void;
  onReviewed: (detail: ReviewDetail) => void;
}) {
  const [choice, setChoice] = useState<Choice>("looks_good");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ReviewApiError | null>(null);

  useEffect(() => {
    if (!open) return;
    setChoice("looks_good");
    setNote("");
    setError(null);
  }, [open]);

  async function submit() {
    setBusy(true);
    setError(null);
    const status = choice === "book_visit" ? "please_book_visit" : hasChanges ? "reviewed_with_changes" : "reviewed";
    try {
      onReviewed(await reviewsApi.submitReview(planId, status, note));
    } catch (caught) {
      setError(caught instanceof ReviewApiError ? caught : new ReviewApiError("Unable to save the review.", 0));
    } finally {
      setBusy(false);
    }
  }

  const options: { value: Choice; label: string; hint: string }[] = [
    {
      value: "looks_good",
      label: "Looks good",
      hint: hasChanges ? "Saved as “reviewed with changes”: you edited, added or removed actions." : "Saved as “reviewed”: no actions changed.",
    },
    { value: "book_visit", label: "Ask the patient to book a visit", hint: "The patient sees a “Book appointment” button on their plan." },
  ];

  return (
    <Dialog open={open} onClose={busy ? () => undefined : onClose} title="Finish review">
      <form
        className="grid gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <fieldset className="grid gap-2">
          <legend className="mb-1 text-sm font-semibold text-slate-700">Outcome</legend>
          {options.map((option) => (
            <label
              key={option.value}
              className={`flex cursor-pointer items-start gap-3 rounded-2xl border p-4 transition ${
                choice === option.value ? "border-cyan-300 bg-cyan-50" : "border-slate-200 hover:bg-slate-50"
              }`}
            >
              <input
                type="radio"
                name="review-outcome"
                className="mt-1 h-4 w-4 accent-cyan-600"
                checked={choice === option.value}
                onChange={() => setChoice(option.value)}
              />
              <span>
                <span className="block text-sm font-semibold text-slate-900">{option.label}</span>
                <span className="block text-xs leading-5 text-slate-500">{option.hint}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <TextArea label="Note to the patient (optional)" value={note} onChange={setNote} maxLength={1000} rows={3} />
        <p className="text-xs leading-5 text-slate-500">
          This records that you looked at this plan. It is self-management support, not a diagnosis or a prescription.
        </p>
        {error ? <IssueList message={error.message} issues={error.issues} /> : null}
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" disabled={busy}>
            {busy ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> : null}
            Submit review
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
