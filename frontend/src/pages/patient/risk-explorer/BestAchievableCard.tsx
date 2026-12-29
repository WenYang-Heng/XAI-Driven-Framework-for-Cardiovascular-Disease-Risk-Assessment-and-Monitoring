import { useEffect, useState } from "react";
import { MessageCircle, Target } from "lucide-react";
import type { AssessmentHistoryItem } from "../assessment-history/AssessmentHistoryPage";
import { useOptionalChatbotContext } from "../chatbot/ChatbotContext";
import { RiskPill, describeChange, formatPercent } from "../risk-display";
import { fetchBestAchievable, type BestAchievable } from "./bestAchievable";

const DOCTOR_NAMES: Record<string, string> = { blood_pressure: "stage 2 blood pressure", glucose: "blood sugar" };

type State = { status: "loading" } | { status: "ready"; best: BestAchievable | null } | { status: "error" };

/**
 * Best achievable on this score (every changeable rule below its cut-off), with an "Ask what if…" button
 * that opens the chat with what-if chips for the rules that apply. Numbers come from the simulator endpoint.
 */
export function BestAchievableCard({ assessment, userId }: { assessment: AssessmentHistoryItem; userId: string }) {
  const chat = useOptionalChatbotContext();
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: "loading" });
    fetchBestAchievable(assessment, userId, controller.signal)
      .then((best) => setState({ status: "ready", best }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ status: "error" });
      });
    return () => controller.abort();
    // Keyed on the assessment id: the history list can hand over a new object for the same result.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [assessment.assessment_id, userId]);

  if (state.status === "loading") {
    return <div aria-hidden="true" className="h-36 rounded-[24px] bg-slate-100 motion-safe:animate-pulse" />;
  }
  if (state.status === "error") {
    return (
      <p className="rounded-[24px] border border-slate-200 bg-slate-50 p-5 text-sm text-slate-600">
        Your best achievable estimate can't be worked out right now. Please try again in a few minutes.
      </p>
    );
  }

  const { best } = state;
  if (!best) return null;
  const lower = best.bestPercentage < best.nowPercentage - 0.05;
  const doctor = best.withYourDoctor.map((item) => DOCTOR_NAMES[item] ?? item);

  return (
    <section aria-label="Best achievable" className="grid gap-4 rounded-[24px] border border-emerald-100 bg-emerald-50/50 p-5 sm:flex sm:items-center sm:justify-between">
      <div className="flex min-w-0 items-start gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-white text-emerald-700">
          <Target aria-hidden="true" className="h-5 w-5" />
        </span>
        <div className="min-w-0 text-sm leading-6">
          <p className="flex flex-wrap items-center gap-2 font-semibold text-slate-900">
            Best you could reach on this score: <span className="text-lg tabular-nums">{formatPercent(best.bestPercentage)}</span>
            <RiskPill level={best.bestBand} />
          </p>
          <p className="text-slate-600">
            {lower
              ? `If every changeable factor were below its cut-off (${describeChange(best.nowPercentage, best.bestPercentage).text} than now). Your age, sex and diagnoses stay as they are.`
              : "None of the changeable factors on this score are raising your estimate. Keep it up."}
          </p>
          {lower && doctor.length ? (
            <p className="text-xs font-semibold text-emerald-800">Includes {doctor.join(" and ")} targets reached with your doctor.</p>
          ) : null}
        </div>
      </div>
      {chat ? (
        <button
          type="button"
          onClick={() => chat.openChat(best.chips)}
          className="inline-flex min-h-[44px] shrink-0 items-center justify-center gap-2 rounded-full bg-cyan-600 px-5 text-white transition hover:bg-cyan-700 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
        >
          <MessageCircle aria-hidden="true" className="h-4 w-4" />
          <span className="text-sm font-semibold">Ask what if…</span>
        </button>
      ) : null}
    </section>
  );
}
