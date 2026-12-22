import { useEffect, useState } from "react";
import { CheckCircle2, Clock3, Info, RefreshCw } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { applicationStatus, type ExpertApplication } from "../../lib/expertApplications";

export function ExpertApplicationNotice({ userId }: { userId: string }) {
  const [status, setStatus] = useState<ExpertApplication["status"] | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const checking = !status && !error;

  useEffect(() => {
    let current = true;
    applicationStatus(userId)
      .then((result) => { if (current) setStatus(result); })
      .catch(() => { if (current) setError("We couldn't check your request. Try again or contact your administrator."); });
    return () => { current = false; };
  }, [attempt, userId]);

  const approved = status === "approved";
  const declined = status === "rejected";
  const Icon = approved ? CheckCircle2 : declined || error ? Info : Clock3;
  return (
    <section aria-label="Domain Expert application" className={`mt-5 flex flex-wrap items-center justify-between gap-4 rounded-2xl border p-4 ${
      approved ? "border-emerald-200 bg-emerald-50" : declined || error ? "border-amber-200 bg-amber-50" : "border-cyan-200 bg-cyan-50"
    }`}>
      <div className="flex min-w-0 flex-1 basis-64 items-start gap-3" role="status">
        <Icon className="mt-0.5 h-5 w-5 shrink-0 text-slate-700" aria-hidden="true" />
        <div>
          <h2 className="text-sm font-bold">
            {approved ? "Domain Expert access approved" : declined ? "Domain Expert request declined"
              : status === "pending" ? "Domain Expert request pending" : "Domain Expert application"}
          </h2>
          <p className="mt-1 text-sm leading-5 text-slate-600">
            {error || (approved ? "Your clinician workspace is ready."
              : declined ? "You still have patient access. Contact your administrator if you need help."
              : checking ? "Checking your request…"
              : "An admin needs to approve your request. You can use your patient account while you wait.")}
          </p>
        </div>
      </div>
      {approved ? (
        <a className="rounded-xl bg-emerald-700 px-4 py-3 text-sm font-semibold text-white hover:bg-emerald-800" href="/home">
          Open clinician workspace
        </a>
      ) : !declined ? (
        <Button type="button" variant="secondary" disabled={checking}
          onClick={() => { setStatus(null); setError(""); setAttempt((n) => n + 1); }}>
          <RefreshCw className={`h-4 w-4 ${checking ? "animate-spin" : ""}`} aria-hidden="true" />
          Check status
        </Button>
      ) : null}
    </section>
  );
}
