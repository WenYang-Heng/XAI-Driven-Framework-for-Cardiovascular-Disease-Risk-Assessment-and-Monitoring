import { useEffect, useState } from "react";
import { Check, ClipboardCheck, RefreshCw, ShieldCheck, X } from "lucide-react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import {
  listApplications, reviewApplication, type ApplicationDecision, type ExpertApplication,
} from "../../lib/expertApplications";

const dateFormat = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" });
type Review = { id: string; decision: ApplicationDecision };

export function ExpertApplications() {
  const [rows, setRows] = useState<ExpertApplication[]>([]);
  const [view, setView] = useState<"pending" | "reviewed">("pending");
  const [review, setReview] = useState<Review | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let current = true;
    listApplications()
      .then((data) => { if (current) setRows(data); })
      .catch((err: Error) => { if (current) setError(err.message); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [refresh]);

  function reload() {
    setLoading(true);
    setError("");
    setNotice("");
    setReview(null);
    setRefresh((n) => n + 1);
  }

  async function confirm() {
    if (!review || saving) return;
    setSaving(true);
    setNotice("");
    try {
      const updated = await reviewApplication(review.id, review.decision);
      setRows((items) => items.map((item) => item.user_id === updated.user_id ? updated : item));
      setNotice(updated.status === "approved"
        ? `${updated.full_name || updated.email} now has Domain Expert access.`
        : `Request declined for ${updated.full_name || updated.email}. Patient access is unchanged.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Refresh to check the status of this request.");
    } finally {
      setSaving(false);
      setReview(null);
    }
  }

  const pending = rows.filter((item) => item.status === "pending").reverse();
  const reviewed = rows.filter((item) => item.status !== "pending")
    .sort((a, b) => Date.parse(b.reviewed_at!) - Date.parse(a.reviewed_at!));
  const visible = view === "pending" ? pending : reviewed;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-1 rounded-2xl bg-slate-200/70 p-1" role="group" aria-label="Application status">
          {(["pending", "reviewed"] as const).map((key) => (
            <button key={key} type="button" aria-pressed={key === view} disabled={saving}
              onClick={() => { setView(key); setNotice(""); setReview(null); }}
              className={`flex min-h-10 items-center gap-2 rounded-xl px-3 text-sm font-semibold transition sm:px-5 ${
                view === key ? "bg-white text-slate-950 shadow-sm" : "text-slate-600 hover:text-slate-950"
              }`}>
              {key === "pending" ? "Pending" : "Reviewed"}
              {!loading && !error && <Badge tone={key === "pending" && pending.length ? "cyan" : "slate"}>
                {key === "pending" ? pending.length : reviewed.length}
              </Badge>}
            </button>
          ))}
        </div>
        <Button type="button" variant="secondary" onClick={reload} disabled={loading || saving}>
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
          Refresh
        </Button>
      </div>

      {notice && <p role="status" className="rounded-2xl bg-emerald-50 p-4 text-sm font-semibold text-emerald-800">{notice}</p>}
      {error ? (
        <p role="alert" className="rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</p>
      ) : loading ? (
        <p role="status" className="p-6 text-center text-sm text-slate-600">Loading applications…</p>
      ) : !visible.length ? (
        <Card className="px-5 py-14 text-center">
          <ClipboardCheck className="mx-auto h-9 w-9 text-cyan-700" aria-hidden="true" />
          <h3 className="mt-4 font-bold">{view === "pending" ? "No pending requests" : "No decisions yet"}</h3>
          <p className="mt-2 text-sm text-slate-600">{view === "pending"
            ? "New Domain Expert registrations will appear here." : "Approved and declined applications will appear here."}</p>
        </Card>
      ) : (
        <>
          {view === "pending" && (
            <p className="flex gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm leading-6 text-amber-950">
              <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
              Email confirmation is off. Verify each applicant’s identity and qualifications before granting clinician access.
            </p>
          )}
          <ul className="space-y-3">
            {visible.map((item) => {
              const confirming = review?.id === item.user_id;
              const approving = review?.decision === "approved";
              const name = item.full_name || item.email;
              return (
                <li key={item.user_id}>
                  <Card className="p-5 sm:p-6">
                    <div className="flex flex-wrap items-center justify-between gap-4">
                      <div className="min-w-0 flex-1 basis-64">
                        <h3 className="break-words font-bold text-slate-950">{item.full_name || "Name unavailable"}</h3>
                        <p className="mt-1 break-all text-sm text-slate-700">{item.email}</p>
                        <p className="mt-2 text-xs text-slate-500">
                          Requested {dateFormat.format(new Date(item.requested_at))}
                          {item.reviewed_at && <> · Reviewed {dateFormat.format(new Date(item.reviewed_at))}</>}
                        </p>
                      </div>
                      {item.status !== "pending" ? (
                        <Badge tone={item.status === "approved" ? "green" : "red"}>
                          {item.status === "approved" ? "Approved" : "Declined"}
                        </Badge>
                      ) : !confirming && (
                        <div className="flex flex-wrap gap-2">
                          <Button type="button" variant="danger" disabled={saving}
                            onClick={() => { setNotice(""); setReview({ id: item.user_id, decision: "rejected" }); }}>
                            <X className="h-4 w-4" aria-hidden="true" /> Decline
                          </Button>
                          <Button type="button" disabled={saving}
                            onClick={() => { setNotice(""); setReview({ id: item.user_id, decision: "approved" }); }}>
                            <Check className="h-4 w-4" aria-hidden="true" /> Approve
                          </Button>
                        </div>
                      )}
                    </div>
                    {confirming && (
                      <div role="group" aria-label="Confirm decision" className="mt-5 rounded-2xl bg-slate-50 p-4">
                        <p className="break-words text-sm font-semibold text-slate-900">
                          {approving ? `Grant ${name} access to the clinician workspace and assigned cases?`
                            : `Decline ${name}’s request and keep patient access?`}
                        </p>
                        <p className="mt-2 break-all font-mono text-xs text-slate-600">Account ID {item.user_id}</p>
                        <div className="mt-4 flex flex-wrap gap-2">
                          <Button type="button" disabled={saving} onClick={confirm}
                            className={approving ? "" : "bg-red-700! hover:bg-red-800!"}>
                            {saving ? "Saving…" : approving ? "Confirm approval" : "Confirm decline"}
                          </Button>
                          <Button type="button" variant="secondary" disabled={saving} onClick={() => setReview(null)}>
                            Cancel
                          </Button>
                        </div>
                      </div>
                    )}
                  </Card>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}
