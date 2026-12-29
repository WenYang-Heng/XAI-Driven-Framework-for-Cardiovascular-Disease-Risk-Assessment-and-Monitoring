import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ClipboardList } from 'lucide-react';
import type { AssessmentFilters, AssessmentListItem, RiskLevel } from '../types';
import { clinicalActionLabels, modelLabels } from '../constants';
import { TEHRAN_MODEL } from '../studies';
import { ApiError, clinicianApi } from '../api';
import { useClinician } from '../ClinicianContext';
import { formatDate, patientName, riskLabel } from '../utils';
import { Button } from '../../../components/ui/Button';
import { DataTable, LinkRow, PageHeader, Segments } from '../../../components/workspace';
import { Badge } from '../../../components/ui/Badge';
import { EmptyState, ErrorBanner, LoadingCard, ReviewStatusBadge, RiskPill, SearchBox } from '../components/Shared';

const statusTabs: { value: NonNullable<AssessmentFilters["status"]> | "all"; label: string }[] = [
  { value: "all", label: "All" },
  { value: "unreviewed", label: "Needs review" },
  { value: "draft", label: "Draft review" },
  { value: "signed_off", label: "Signed off" },
];

/** /assessments?status=&risk=&q=&unlinked=1 — every filter lives in the URL so views can be bookmarked. */
export function AssessmentsPage() {
  const { clinicianId } = useClinician();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const status = (params.get("status") ?? undefined) as AssessmentFilters["status"];
  const riskLevel = (params.get("risk") ?? undefined) as RiskLevel | undefined;
  const unlinked = params.get("unlinked") === "1";
  const [search, setSearch] = useState(params.get("q") ?? "");
  const [items, setItems] = useState<AssessmentListItem[] | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  const update = (key: string, value?: string) =>
    setParams((current) => {
      const next = new URLSearchParams(current);
      if (key !== "page" && (current.get(key) ?? "") !== (value ?? "")) next.delete("page");
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    }, { replace: true });

  // Debounce the search box into the URL.
  useEffect(() => {
    const timer = window.setTimeout(() => update("q", search.trim() || undefined), 250);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  const pageSize = 50;
  const page = Math.max(0, Number.parseInt(params.get("page") ?? "0", 10) || 0);
  const q = params.get("q") ?? undefined;
  const filtered = Boolean(status || riskLevel || unlinked || q || page);
  useEffect(() => {
    let current = true;
    setItems(null);
    setError(null);
    clinicianApi
      .listAssessments(clinicianId, { status, risk_level: riskLevel, unlinked, q, limit: pageSize + 1, offset: page * pageSize })
      .then((rows) => current && setItems(rows))
      .catch((caught: ApiError) => current && setError(caught));
    return () => {
      current = false;
    };
  }, [clinicianId, status, riskLevel, unlinked, q, page]);

  return (
    <>
      <PageHeader title="Assessments" subtitle="Every assessment you have run, newest first." />

      <div className="mb-5 space-y-3">
        <Segments
          label="Review status"
          value={status ?? "all"}
          options={statusTabs}
          onChange={(next) => update("status", next === "all" ? undefined : next)}
        />
        <div className="flex flex-wrap items-center gap-3">
          <SearchBox label="Search by patient, reference or visit" value={search} onChange={setSearch} />
          <select
            className="min-h-12 rounded-xl border border-slate-200 bg-white px-3 text-sm"
            value={riskLevel ?? ""}
            onChange={(event) => update("risk", event.target.value || undefined)}
            aria-label="Risk category"
          >
            <option value="">All risk categories</option>
            {(["high", "moderate", "low"] as RiskLevel[]).map((level) => (
              <option key={level} value={level}>{riskLabel(level)} risk</option>
            ))}
          </select>
          <label className="flex min-h-11 items-center gap-2 text-sm font-semibold text-slate-700">
            <input type="checkbox" className="h-4 w-4 accent-cyan-600" checked={unlinked} onChange={(event) => update("unlinked", event.target.checked ? "1" : undefined)} />
            Without a patient
          </label>
        </div>
      </div>

      {error ? <ErrorBanner message={error.message} details={error.details} /> : null}
      {!items && !error ? <LoadingCard label="Loading assessments…" /> : null}
      {items && !items.length ? (
        filtered
          ? <EmptyState icon={ClipboardList} title="No assessments match" description="Try another filter or search." />
          : (
            <EmptyState
              icon={ClipboardList}
              title="No assessments yet"
              description="Each 10-year CVD risk assessment you run is listed here."
              actionLabel="New assessment"
              onAction={() => navigate("/assessments/new")}
            />
          )
      ) : null}
      {items?.length ? (
        <DataTable label="Assessments" head={["Patient", "Assessed", "Risk", "Review", "Action taken", "Follow-up"]}>
          {items.slice(0, pageSize).map((row) => (
            <LinkRow key={row.result_id} to={`/assessments/${row.result_id}`}>
              <td className="px-4 py-3.5">
                <Link to={`/assessments/${row.result_id}`} className={`font-semibold hover:text-cyan-700 hover:underline ${row.patient_case_id ? "text-slate-950" : "text-slate-700"}`}>
                  {patientName(row)}
                </Link>
                {/* Named only when it is not the usual model, so an unusual one stands out. */}
                {row.model_name !== TEHRAN_MODEL ? <span className="block text-xs text-slate-600">{modelLabels[row.model_name] ?? row.model_name}</span> : null}
              </td>
              <td className="px-4 py-3.5">
                <span className="whitespace-nowrap">{formatDate(row.assessed_at)}</span>
                {row.visit_label ? <span className="block text-xs text-slate-600">{row.visit_label}</span> : null}
              </td>
              <td className="px-4 py-3.5"><RiskPill outcome={row.outcome} level={row.risk_level} score={row.risk_score} safety={row.safety} /></td>
              <td className="whitespace-nowrap px-4 py-3.5">
                {row.entered_in_error_at ? <Badge tone="red">Entered in error</Badge> : <ReviewStatusBadge status={row.review_status} />}
              </td>
              <td className="px-4 py-3.5">{row.clinical_action ? clinicalActionLabels[row.clinical_action] : "–"}</td>
              <td className="whitespace-nowrap px-4 py-3.5">{formatDate(row.follow_up_on)}</td>
            </LinkRow>
          ))}
        </DataTable>
      ) : null}
      {items && (page > 0 || items.length > pageSize) ? (
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="secondary" disabled={page === 0} onClick={() => update("page", String(page - 1))}>Previous</Button>
          <Button variant="secondary" disabled={items.length <= pageSize} onClick={() => update("page", String(page + 1))}>Next</Button>
        </div>
      ) : null}
    </>
  );
}
