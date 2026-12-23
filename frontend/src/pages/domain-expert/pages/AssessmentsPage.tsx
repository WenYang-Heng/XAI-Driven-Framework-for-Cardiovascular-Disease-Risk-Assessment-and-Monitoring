import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { ClipboardList, Plus, Search } from 'lucide-react';
import type { AssessmentFilters, AssessmentListItem, RiskLevel } from '../types';
import { clinicalActionLabels, modelLabels } from '../constants';
import { ApiError, clinicianApi } from '../api';
import { useClinician } from '../ClinicianContext';
import { formatDate, riskLabel } from '../utils';
import { Button } from '../../../components/ui/Button';
import { Card } from '../../../components/ui/Card';
import { PageHeader } from '../components/Layout';
import { Badge } from '../../../components/ui/Badge';
import { EmptyState, ErrorBanner, LoadingCard, ReviewStatusBadge, RiskPill } from '../components/Shared';
import { patientName } from './HomePage';

const statusTabs: { id: AssessmentFilters["status"] | "all"; label: string }[] = [
  { id: "all", label: "All" },
  { id: "unreviewed", label: "Needs review" },
  { id: "draft", label: "Drafts" },
  { id: "signed_off", label: "Signed off" },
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
      <PageHeader
        title="Assessments"
        actions={
          <Button onClick={() => navigate("/assessments/new")}>
            <Plus className="h-4 w-4" />
            New assessment
          </Button>
        }
      />

      <Card className="p-4">
        <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
          <div className="flex flex-wrap gap-2">
            {statusTabs.map((tab) => {
              const selected = (status ?? "all") === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => update("status", tab.id === "all" ? undefined : tab.id)}
                  className={`min-h-10 rounded-2xl px-4 text-sm font-semibold transition ${
                    selected ? "bg-slate-950 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                  }`}
                >
                  {tab.label}
                </button>
              );
            })}
          </div>
          <div className="flex flex-col gap-3 md:flex-row md:items-center">
            <label className="flex min-h-11 items-center gap-2 rounded-2xl border border-slate-200 px-3 focus-within:border-cyan-400 focus-within:ring-4 focus-within:ring-cyan-100">
              <Search className="h-4 w-4 text-slate-400" />
              <input
                className="w-56 bg-transparent text-sm outline-none"
                placeholder="Patient, reference or visit"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </label>
            <select
              className="min-h-11 rounded-2xl border border-slate-200 bg-white px-3 text-sm"
              value={riskLevel ?? ""}
              onChange={(event) => update("risk", event.target.value || undefined)}
              aria-label="Risk band"
            >
              <option value="">All risk bands</option>
              {(["high", "moderate", "low"] as RiskLevel[]).map((level) => (
                <option key={level} value={level}>{riskLabel(level)} risk</option>
              ))}
            </select>
            <label className="flex items-center gap-2 text-sm font-semibold text-slate-600">
              <input type="checkbox" className="h-4 w-4 accent-cyan-600" checked={unlinked} onChange={(event) => update("unlinked", event.target.checked ? "1" : undefined)} />
              Without a patient
            </label>
          </div>
        </div>
      </Card>

      <div className="mt-6">
        {error ? <ErrorBanner message={error.message} details={error.details} /> : null}
        {!items && !error ? <LoadingCard label="Loading assessments…" /> : null}
        {items && !items.length ? (
          <EmptyState
            icon={ClipboardList}
            title="No assessments match"
            description="Try another filter."
            actionLabel="New assessment"
            onAction={() => navigate("/assessments/new")}
          />
        ) : null}
        {items?.length ? (
          <Card className="overflow-x-auto p-0">
            <table className="w-full min-w-[880px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-5 py-3 font-bold">Date</th>
                  <th className="px-5 py-3 font-bold">Patient</th>
                  <th className="px-5 py-3 font-bold">Risk</th>
                  <th className="px-5 py-3 font-bold">Review</th>
                  <th className="px-5 py-3 font-bold">Action</th>
                  <th className="px-5 py-3 font-bold">Follow-up</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.slice(0, pageSize).map((row) => (
                  <tr key={row.result_id} onClick={() => navigate(`/assessments/${row.result_id}`)} className="cursor-pointer transition hover:bg-cyan-50/50">
                    <td className="px-5 py-4 text-slate-700">
                      {formatDate(row.assessed_at)}
                      {row.visit_label ? <span className="block text-xs text-slate-500">{row.visit_label}</span> : null}
                    </td>
                    <td className="px-5 py-4">
                      <p className={`font-semibold ${row.patient_case_id ? "text-slate-900" : "italic text-slate-500"}`}>{patientName(row)}</p>
                      <p className="text-xs text-slate-500">{modelLabels[row.model_name] ?? row.model_name}</p>
                    </td>
                    <td className="px-5 py-4"><RiskPill outcome={row.outcome} level={row.risk_level} score={row.risk_score} safety={row.safety} /></td>
                    <td className="px-5 py-4">
                      {row.entered_in_error_at ? <Badge tone="red">Entered in error</Badge> : <ReviewStatusBadge status={row.review_status} />}
                    </td>
                    <td className="px-5 py-4 text-slate-600">{row.clinical_action ? clinicalActionLabels[row.clinical_action] : "–"}</td>
                    <td className="px-5 py-4 text-slate-600">{formatDate(row.follow_up_on)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        ) : null}
        {items && (page > 0 || items.length > pageSize) ? (
          <div className="mt-4 flex justify-end gap-2">
            <Button disabled={page === 0} onClick={() => update("page", String(page - 1))}>Previous</Button>
            <Button disabled={items.length <= pageSize} onClick={() => update("page", String(page + 1))}>Next</Button>
          </div>
        ) : null}
      </div>
    </>
  );
}
