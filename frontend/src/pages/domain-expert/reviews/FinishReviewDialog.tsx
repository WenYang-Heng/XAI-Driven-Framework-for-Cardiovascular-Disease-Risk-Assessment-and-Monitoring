import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { Dialog } from "../../../components/ui/Dialog";
import { reviewsApi, ReviewApiError, type ReviewDetail } from "../reviewsApi";
import { IssueList, TextArea } from "./fields";

/**
 * Saves the review: as reviewed_with_changes when any action was edited, added or removed since the last review,
 * otherwise as reviewed. (The "ask the patient to book a visit" outcome was dropped from the UI; server-api still
 * accepts please_book_visit and the patient page still shows older plans with it.)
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
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ReviewApiError | null>(null);

  useEffect(() => {
    if (!open) return;
    setNote("");
    setError(null);
  }, [open]);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      onReviewed(await reviewsApi.submitReview(planId, hasChanges ? "reviewed_with_changes" : "reviewed", note));
    } catch (caught) {
      setError(caught instanceof ReviewApiError ? caught : new ReviewApiError("Unable to save the review.", 0));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onClose={busy ? () => undefined : onClose} title="Finish review">
      <form
        className="grid gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <p className="rounded-2xl bg-slate-50 px-4 py-3 text-sm leading-6 text-slate-700">
          {hasChanges
            ? "Saved as “reviewed with changes”: you edited, added or removed actions."
            : "Saved as “reviewed”: no actions changed."}
        </p>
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
