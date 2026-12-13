import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, ClipboardCheck, Pencil, Plus, SlidersHorizontal, Trash2 } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { Card } from "../../../components/ui/Card";
import { SURFACE } from "../../../components/ui/surface";
import { alsoHelpsWithText, categoryStyle } from "../../patient/action-plan/categoryStyle";
import { DoctorChip, DriverChip, MoreDetails, PillarHeading, SafetyChip } from "../../patient/action-plan/PlanCard";
import { goalLabel, sentenceCase } from "../../patient/action-plan/progress";
import { ReviewChip, type ReviewChipKind } from "../../patient/action-plan/ReviewStatus";
import { SCREENING_QUESTIONS } from "../../patient/action-plan/safetyMessages";
import type { PlanItem } from "../../patient/action-plan/types";
import { PageHeader } from "../components/Layout";
import { ErrorBanner, LoadingCard } from "../components/Shared";
import { formatDate } from "../utils";
import { reviewsApi, ReviewApiError, type ItemFeedback, type Pillar, type ReviewDetail, type ReviewItem, type ReviewStatus } from "../reviewsApi";
import { FinishReviewDialog } from "./FinishReviewDialog";
import { ItemEditorDialog, RemoveItemDialog, type EditorTarget } from "./ItemDialogs";
import {
  CLEARANCE_OPTIONS,
  DIET_TAGS,
  FLAG_LABELS,
  INPUT_LABELS,
  isSafetyItem,
  isVeryHighBp,
  PILLARS,
  PREFERENCE_LABELS,
  REASON_LABEL,
  humanize,
} from "./reviewLabels";
import { StandingInstructionsPanel } from "./StandingInstructionsPanel";

const MAX_ITEMS = 10;

const STATUS_TEXT: Record<ReviewStatus, string> = {
  not_reviewed: "Not reviewed yet",
  reviewed: "Reviewed",
  reviewed_with_changes: "Reviewed with changes",
  please_book_visit: "Visit requested",
};

/** One plan: patient context on the left, the plan's actions (edit, remove, add) and "Finish review" on the right. */
export function PlanReviewPage() {
  const { planId = "" } = useParams();
  const [detail, setDetail] = useState<ReviewDetail | null>(null);
  const [error, setError] = useState<ReviewApiError | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [editor, setEditor] = useState<EditorTarget | null>(null);
  const [removing, setRemoving] = useState<ReviewItem | null>(null);
  const [finishing, setFinishing] = useState(false);
  const [instructionsOpen, setInstructionsOpen] = useState(false);

  useEffect(() => {
    let current = true;
    setDetail(null);
    setError(null);
    reviewsApi
      .detail(planId)
      .then((body) => current && setDetail(body))
      .catch((caught: ReviewApiError) => current && setError(caught));
    return () => {
      current = false;
    };
  }, [planId]);

  const crumbs = [{ label: "Plan reviews", to: "/reviews" }, { label: detail?.patient.full_name ?? "Plan" }];
  if (error) {
    return (
      <>
        <PageHeader title="Review action plan" crumbs={crumbs} />
        <ErrorBanner message={error.message} details={error.issues} />
      </>
    );
  }
  if (!detail) {
    return (
      <>
        <PageHeader title="Review action plan" crumbs={crumbs} />
        <LoadingCard label="Loading the plan…" />
      </>
    );
  }

  const plan = detail.action_plan;
  const changes = changesSinceReview(detail);
  const yesAnswers = Object.entries(plan.preferences?.screening ?? {})
    .filter(([, value]) => value)
    .map(([key]) => key);

  const updated = (next: ReviewDetail, text: string) => {
    setDetail(next);
    setMessage(text);
    setEditor(null);
    setRemoving(null);
  };

  return (
    <>
      <PageHeader
        title="Review action plan"
        crumbs={crumbs}
        subtitle={
          <>
            {detail.patient.full_name} · {plan.title || "Action plan"} · made {formatDate(plan.created_at)}
          </>
        }
        actions={
          <>
            <Button variant="secondary" onClick={() => setInstructionsOpen(true)}>
              <SlidersHorizontal aria-hidden="true" className="h-4 w-4" />
              Standing instructions
            </Button>
            <Button onClick={() => setFinishing(true)}>
              <ClipboardCheck aria-hidden="true" className="h-4 w-4" />
              Finish review
            </Button>
          </>
        }
      />

      <ReviewStateLine detail={detail} />

      {message ? (
        <div role="status" className="mb-4 flex flex-wrap items-center gap-2 rounded-2xl border border-emerald-100 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          <CheckCircle2 aria-hidden="true" className="h-4 w-4" />
          <span className="flex-1">{message}</span>
          <Link to="/reviews" className="font-semibold underline-offset-2 hover:underline">
            Back to the queue
          </Link>
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[320px_minmax(0,1fr)] lg:items-start">
        <PatientContext detail={detail} yesAnswers={yesAnswers} onOpenInstructions={() => setInstructionsOpen(true)} />
        <PlanItems
          detail={detail}
          onEdit={(item) => setEditor({ kind: "edit", item })}
          onRemove={setRemoving}
          onAdd={(pillar) => setEditor({ kind: "add", pillar })}
        />
      </div>

      <ItemEditorDialog planId={plan.action_plan_id} target={editor} onClose={() => setEditor(null)} onSaved={updated} />
      <RemoveItemDialog planId={plan.action_plan_id} item={removing} onClose={() => setRemoving(null)} onRemoved={updated} />
      <FinishReviewDialog
        open={finishing}
        planId={plan.action_plan_id}
        hasChanges={changes}
        onClose={() => setFinishing(false)}
        onReviewed={(next) => {
          setFinishing(false);
          updated(next, `Review saved: ${STATUS_TEXT[next.action_plan.review.status].toLowerCase()}. The patient can see it on their plan.`);
        }}
      />
      <StandingInstructionsPanel
        open={instructionsOpen}
        patientId={detail.patient.patient_id}
        patientName={detail.patient.full_name}
        saved={detail.care_directive}
        yesAnswers={yesAnswers}
        onClose={() => setInstructionsOpen(false)}
        onSaved={(saved) => {
          setInstructionsOpen(false);
          setDetail({ ...detail, care_directive: saved });
          setMessage("Standing instructions saved. They apply to the next plan the patient generates.");
        }}
      />
    </>
  );
}

/** Any edit, addition or removal since the latest review (all of them when there is no review yet). */
function changesSinceReview(detail: ReviewDetail) {
  const since = detail.latest_review?.reviewed_at ? new Date(detail.latest_review.reviewed_at).getTime() : null;
  return detail.feedback.some(
    (row) => row.verdict !== "ok" && (since === null || !row.created_at || new Date(row.created_at).getTime() > since),
  );
}

function ReviewStateLine({ detail }: { detail: ReviewDetail }) {
  const { review } = detail.action_plan;
  const flags = review.flags.map((flag) => FLAG_LABELS[flag] ?? humanize(flag));
  const kind: ReviewChipKind =
    review.status === "please_book_visit"
      ? "visit"
      : review.status !== "not_reviewed"
        ? review.modified_since_review ? "changed" : "reviewed"
        : review.requested_at ? "waiting" : "draft";
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
      <ReviewChip kind={kind}>{STATUS_TEXT[review.status]}</ReviewChip>
      {review.reviewed_at ? <span className="text-slate-500">Last review {formatDate(review.reviewed_at)}{review.reviewed_by ? ` by ${review.reviewed_by}` : ""}</span> : null}
      {review.requested_at ? <span className="text-slate-500">· Asked {formatDate(review.requested_at)}</span> : null}
      {flags.map((flag) => (
        <span key={flag} className="rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 ring-1 ring-amber-200">
          {flag}
        </span>
      ))}
      {review.modified_since_review ? (
        <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 ring-1 ring-amber-200">Changed by the patient since your review</span>
      ) : null}
    </div>
  );
}

// ---------- Left: patient context ----------

function PatientContext({ detail, yesAnswers, onOpenInstructions }: { detail: ReviewDetail; yesAnswers: string[]; onOpenInstructions: () => void }) {
  const { assessment, assessment_input: input, risk_factors: factors, care_directive: directive } = detail;
  const preferences = detail.action_plan.preferences;
  const acknowledged = directive?.acknowledged_safety_flags ?? [];
  const inputs = INPUT_LABELS.filter(({ key }) => input[key] !== null && input[key] !== undefined && input[key] !== "");
  const chips = preferences
    ? [preferences.time_per_day, preferences.readiness, ...(preferences.main_barriers ?? []), ...(preferences.diets ?? [])]
        .filter((value): value is string => Boolean(value))
        .map((value) => PREFERENCE_LABELS[value] ?? humanize(value))
    : [];
  if (preferences?.takes_prescribed_medicine) chips.push("Takes prescribed medicine");

  return (
    <aside className="grid gap-4 lg:sticky lg:top-5" aria-label="Patient context">
      <Card className="p-5">
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Estimated 10-year risk</p>
        <p className="mt-1 text-2xl font-bold text-slate-950">
          {typeof assessment.risk_score === "number" ? `${Math.round(assessment.risk_score * 100)}%` : "–"}
          {assessment.risk_category ? <span className="ml-2 text-sm font-semibold text-slate-600">{humanize(assessment.risk_category)}</span> : null}
        </p>
        <p className="text-xs text-slate-500">Model estimate · assessed {formatDate(assessment.assessed_at ?? assessment.created_at)}</p>

        {inputs.length ? (
          <dl className="mt-4 grid grid-cols-2 gap-x-3 gap-y-2 text-sm">
            {inputs.map(({ key, label, format }) => (
              <div key={key}>
                <dt className="text-xs text-slate-500">{label}</dt>
                <dd className="font-semibold text-slate-900">{format ? format(input[key]) : humanize(String(input[key]))}</dd>
              </div>
            ))}
          </dl>
        ) : null}
        {assessment.missing_inputs?.length ? (
          <p className="mt-3 text-xs text-amber-800">Missing: {assessment.missing_inputs.map(humanize).join(", ")}</p>
        ) : null}
      </Card>

      {factors.length ? (
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-900">Risk factors in plan order</h2>
          <ol className="mt-2 grid gap-1.5 text-sm">
            {factors.map((factor) => (
              <li key={factor.key} className="flex items-start gap-2">
                {factor.driver_rank ? (
                  <span className="rounded-full bg-cyan-600 px-2 py-0.5 text-[11px] font-semibold text-white" title="Rank in the model's SHAP explanation">
                    #{factor.driver_rank}
                  </span>
                ) : (
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600">–</span>
                )}
                <span className="text-slate-800">
                  {factor.label}
                  {factor.detail ? <span className="block text-xs text-slate-500">{factor.detail}</span> : null}
                </span>
              </li>
            ))}
          </ol>
        </Card>
      ) : null}

      <Card className="p-5">
        <h2 className="text-sm font-semibold text-slate-900">Safety answers</h2>
        {yesAnswers.length ? (
          <ul className="mt-2 grid gap-2 text-sm">
            {yesAnswers.map((key) => {
              const seen = acknowledged.includes(key);
              return (
                <li key={key} className={`rounded-xl px-3 py-2 ${seen ? "bg-slate-50 text-slate-700" : "bg-amber-50 text-amber-900 ring-1 ring-amber-200"}`}>
                  <span className="font-semibold">Yes:</span> {SCREENING_QUESTIONS.find((question) => question.key === key)?.label ?? key}
                  <span className="block text-xs">{seen ? "You've acknowledged this." : "Not acknowledged: activity stays light."}</span>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="mt-1 text-sm text-slate-500">{preferences?.screening ? "“No” to every question." : "Not asked on this plan."}</p>
        )}
        {chips.length ? (
          <>
            <h2 className="mt-4 text-sm font-semibold text-slate-900">Patient preferences</h2>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {chips.map((chip) => (
                <span key={chip} className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700 ring-1 ring-slate-200">
                  {chip}
                </span>
              ))}
            </div>
          </>
        ) : null}
      </Card>

      <Card className="p-5">
        <h2 className="text-sm font-semibold text-slate-900">Standing instructions</h2>
        <DirectiveSummary detail={detail} />
        <Button variant="secondary" className="mt-3 w-full" onClick={onOpenInstructions}>
          {directive ? "Edit instructions" : "Set instructions"}
          <ChevronRight aria-hidden="true" className="h-4 w-4" />
        </Button>
      </Card>
    </aside>
  );
}

function DirectiveSummary({ detail }: { detail: ReviewDetail }) {
  const directive = detail.care_directive;
  if (!directive) return <p className="mt-1 text-sm text-slate-500">None yet. Plans follow the rules and the patient's answers.</p>;
  const lines = [
    directive.exercise_clearance ? `Exercise: ${CLEARANCE_OPTIONS.find((option) => option.value === directive.exercise_clearance)?.label.toLowerCase()}` : null,
    directive.max_minutes || directive.max_sessions
      ? `Up to ${[directive.max_minutes ? `${directive.max_minutes} min` : null, directive.max_sessions ? `${directive.max_sessions} days a week` : null].filter(Boolean).join(", ")}`
      : null,
    ...directive.clinical_diet_tags.map((tag) => DIET_TAGS.find((entry) => entry.key === tag)?.label ?? tag),
    directive.foods_to_avoid.length ? `Avoid: ${directive.foods_to_avoid.join(", ")}` : null,
    directive.follow_up_timing ? `Follow-up ${directive.follow_up_timing}` : null,
    directive.doctor_note ? "Standing note set" : null,
  ].filter((line): line is string => Boolean(line));
  return lines.length ? (
    <ul className="mt-2 grid gap-1 text-sm text-slate-700">
      {lines.map((line) => (
        <li key={line}>• {line}</li>
      ))}
    </ul>
  ) : (
    <p className="mt-1 text-sm text-slate-500">Saved, with nothing set.</p>
  );
}

// ---------- Right: the plan's actions ----------

function PlanItems({
  detail,
  onEdit,
  onRemove,
  onAdd,
}: {
  detail: ReviewDetail;
  onEdit: (item: ReviewItem) => void;
  onRemove: (item: ReviewItem) => void;
  onAdd: (pillar: Pillar) => void;
}) {
  const plan = detail.action_plan;
  const exercise = plan.constraints?.exercise;
  const veryHighBp = isVeryHighBp(detail.assessment_input) || exercise?.restricted_reason === "very_high_blood_pressure";
  const removed = detail.feedback.filter((row) => row.verdict === "removed");
  const full = plan.items.length >= MAX_ITEMS;

  return (
    <section className="grid gap-5" aria-label="Plan actions">
      {plan.review.clearance_suspended || veryHighBp ? (
        <div role="alert" className="flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm leading-6 text-amber-900">
          <AlertTriangle aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-amber-700" />
          <p>
            {veryHighBp
              ? `Very high blood pressure on the assessment (${detail.assessment_input.systolic_bp ?? "–"}/${detail.assessment_input.diastolic_bp ?? "–"} mmHg): the plan has no exercise actions, and exercise actions can't be added.`
              : "A new “yes” safety answer suspended your exercise clearance: activity stays light until you acknowledge it in Standing instructions."}
            {plan.review.clearance_suspended && veryHighBp ? " Your exercise clearance is suspended." : ""}
          </p>
        </div>
      ) : null}

      {PILLARS.map(({ key, label }) => {
        const items = plan.items.filter((item) => item.pillar === key);
        const blocked = key === "exercise" && (veryHighBp || exercise?.allowed === false);
        return (
          <div key={key} className="grid gap-3">
            <PillarHeading
              pillar={key}
              action={
                <Button
                  variant="ghost"
                  onClick={() => onAdd(key)}
                  disabled={full || (key === "exercise" && veryHighBp)}
                  title={full ? `A plan can have at most ${MAX_ITEMS} actions` : undefined}
                  aria-label={`Add a ${label.toLowerCase()} action`}
                >
                  <Plus aria-hidden="true" className="h-4 w-4" />
                  Add
                </Button>
              }
            />
            {items.length ? (
              items.map((item) => (
                <ItemCard
                  key={item.action_item_id}
                  item={item}
                  feedback={detail.feedback}
                  canRemove={plan.items.length > 1}
                  onEdit={() => onEdit(item)}
                  onRemove={() => onRemove(item)}
                />
              ))
            ) : (
              <p className="rounded-[20px] border border-dashed border-slate-200 p-5 text-sm text-slate-500">
                {blocked
                  ? exercise?.restricted_reason === "doctor_instruction"
                    ? "No exercise actions: your standing instruction says no exercise."
                    : "No exercise actions while blood pressure is very high."
                  : "No actions here."}
              </p>
            )}
          </div>
        );
      })}

      {removed.length ? (
        <details className="rounded-2xl border border-slate-200 bg-white px-4 py-3">
          <summary className="cursor-pointer text-sm font-semibold text-slate-700">Removed ({removed.length})</summary>
          <ul className="mt-2 grid gap-2 text-sm">
            {removed.map((row, index) => (
              <li key={row.feedback_id ?? index} className="text-slate-600">
                <span className="line-through">{row.before_json?.title ?? "Action"}</span>
                {row.reason_codes?.length ? <span className="ml-2 text-xs">{row.reason_codes.map((code) => REASON_LABEL[code] ?? code).join(", ")}</span> : null}
                {row.comment ? <span className="block text-xs italic">“{row.comment}”</span> : null}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}

/** The clinician's item in the patient's card shape, so the shared patient components can draw it. */
function asPlanItem(item: ReviewItem): PlanItem {
  return {
    id: item.action_item_id,
    factorKey: item.factor_key,
    pillar: item.pillar,
    driver: item.driver ?? null,
    goal: item.goal
      ? { target: item.goal.target, sessionsPerWeek: item.goal.sessions_per_week, suggestedDays: item.goal.suggested_days ?? [] }
      : null,
    helpsWith: [],
    alsoCovers: item.also_covers ?? [],
    templateId: item.template_id ?? null,
    title: item.title,
    priority: "Supportive",
    factor: "",
    timeframe: item.timeframe ?? "",
    reason: item.reason ?? "",
    nextStep: item.next_step ?? "",
    barrier: item.barrier_plan ?? "",
    measure: item.measure ?? "",
    specificExamples: item.specific_examples ?? [],
    guidelineSources: item.guideline_sources ?? [],
    source: item.source,
    locked: item.locked,
  };
}

function latestVerdict(feedback: ItemFeedback[], itemId: string) {
  const rows = feedback.filter((row) => row.action_item_id === itemId && (row.verdict === "edited" || row.verdict === "added"));
  return rows[rows.length - 1] ?? null;
}

/** Same card as the patient sees (icon tile, chips, goal box, numbered details), with the doctor's controls. */
function ItemCard({
  item,
  feedback,
  canRemove,
  onEdit,
  onRemove,
}: {
  item: ReviewItem;
  feedback: ItemFeedback[];
  canRemove: boolean;
  onEdit: () => void;
  onRemove: () => void;
}) {
  const [open, setOpen] = useState(false);
  const plan = asPlanItem(item);
  const category = categoryStyle(item.factor_key);
  const CategoryIcon = category.icon;
  const verdict = latestVerdict(feedback, item.action_item_id);
  const fromDoctor = item.locked || item.source === "doctor";

  return (
    <article className={`${SURFACE} p-5 sm:p-6`}>
      <header className="flex items-start gap-3">
        <span aria-hidden="true" className={`grid h-12 w-12 shrink-0 place-items-center rounded-2xl ring-1 ${category.tile}`}>
          <CategoryIcon className="h-6 w-6" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-slate-600">{category.label}</span>
            {fromDoctor ? (
              <DoctorChip label="Doctor" />
            ) : (
              <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700 ring-1 ring-slate-200">
                {item.source === "template" ? "Template" : "AI"}
              </span>
            )}
            {plan.driver ? <DriverChip driver={plan.driver} /> : null}
            {isSafetyItem(item) ? <SafetyChip label="Required for safety" /> : null}
            {verdict ? (
              <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-800 ring-1 ring-indigo-200">
                {verdict.verdict}
                {verdict.reason_codes?.length ? ` · ${verdict.reason_codes.map((code) => REASON_LABEL[code] ?? code).join(", ")}` : ""}
              </span>
            ) : null}
          </div>
          <h3 className="mt-0.5 text-lg font-bold tracking-tight text-slate-950">{item.title}</h3>
        </div>
      </header>

      {item.reason ? (
        <p className="mt-3 text-sm leading-6 text-slate-700">
          <span className="font-semibold text-slate-900">Why this matters: </span>
          {item.reason}
        </p>
      ) : null}
      {alsoHelpsWithText(item.also_covers) ? <p className="mt-1 text-sm text-slate-500">{alsoHelpsWithText(item.also_covers)}</p> : null}

      <section className="mt-4 rounded-2xl bg-slate-50 p-4" aria-label="Goal">
        <p className="text-[11px] font-bold uppercase tracking-wider text-cyan-800">Goal</p>
        <p className="mt-1 font-semibold leading-6 text-slate-900">{sentenceCase(plan.goal?.target || plan.nextStep)}</p>
        {plan.goal ? <p className="mt-0.5 text-sm text-slate-600">{goalLabel(plan.goal)}</p> : null}
      </section>

      <footer className="mt-4 flex flex-wrap items-center gap-2">
        <Button variant="secondary" onClick={onEdit}>
          <Pencil aria-hidden="true" className="h-4 w-4" />
          Edit
        </Button>
        <Button variant="danger" onClick={onRemove} disabled={!canRemove} title={canRemove ? undefined : "A plan needs at least one action"}>
          <Trash2 aria-hidden="true" className="h-4 w-4" />
          Remove
        </Button>
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
          className="ml-auto flex min-h-11 items-center gap-1.5 rounded-2xl px-3 text-sm font-semibold text-cyan-700 transition hover:bg-cyan-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
        >
          {open ? "Less" : "More"}
          <ChevronDown aria-hidden="true" className={`h-4 w-4 motion-safe:transition-transform ${open ? "rotate-180" : ""}`} />
        </button>
      </footer>

      {open ? <MoreDetails plan={plan} /> : null}
    </article>
  );
}
