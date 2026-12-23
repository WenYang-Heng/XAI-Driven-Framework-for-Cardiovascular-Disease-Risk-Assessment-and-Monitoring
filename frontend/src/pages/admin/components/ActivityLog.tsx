import { useEffect, useState } from "react";
import { Badge } from "../../../components/ui/Badge";
import { Button } from "../../../components/ui/Button";
import { Card } from "../../../components/ui/Card";
import { actionLabel } from "../summaries";
import type { LogCategory, LogPage } from "../types";
import { useAdminData } from "../useAdminData";
import { Choice, Loadable, PERIODS, Table, formatDateTime } from "./parts";

const PAGE_SIZE = 20;
const CATEGORIES: { value: LogCategory | ""; label: string }[] = [
  { value: "", label: "Everything" }, { value: "sign_in", label: "Sign-ins" }, { value: "assessment", label: "Assessments" },
  { value: "patient", label: "Patient records" }, { value: "plan", label: "Plans and reminders" }, { value: "batch", label: "Batch uploads" },
  { value: "admin", label: "Admin actions" }, { value: "other", label: "Other" },
];
const roleLabels: Record<string, string> = { ADMIN: "Administrator", DOMAIN_EXPERT: "Clinician", GENERAL_USER: "Patient" };

export function ActivityLog({ failuresOnly = false }: { failuresOnly?: boolean }) {
  const [filters, setFilters] = useState({ category: "" as LogCategory | "", status: failuresOnly ? "failed" : "", days: 30, sort: "desc" });
  const [typed, setTyped] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);

  useEffect(() => {
    const timer = setTimeout(() => { setSearch(typed.trim()); setPage(1); }, 300);
    return () => clearTimeout(timer);
  }, [typed]);

  function change(next: Partial<typeof filters>) {
    setFilters((current) => ({ ...current, ...next }));
    setPage(1);
  }

  const query = new URLSearchParams({
    page: String(page), page_size: String(PAGE_SIZE), sort_order: filters.sort, days: String(filters.days), search,
    ...(filters.category ? { category: filters.category } : {}), ...(filters.status ? { status: filters.status } : {}),
  });
  const { data, error, reload } = useAdminData<LogPage>(`activity-logs?${query}`);

  return (
    <Card className="p-6">
      <div className="flex flex-wrap items-center gap-4">
        <label className="flex min-w-56 flex-1 items-center gap-2 text-sm font-semibold text-slate-700">
          Search
          <input
            type="search" value={typed} maxLength={100} onChange={(event) => setTyped(event.target.value)} placeholder="Name, email or user ID"
            className="min-h-11 w-full rounded-xl border border-slate-200 bg-white px-3 font-normal"
          />
        </label>
        <Choice label="Show" value={filters.category} options={CATEGORIES} onChange={(category) => change({ category })} />
        <Choice label="Result" value={filters.status} onChange={(status) => change({ status })}
          options={[{ value: "", label: "All" }, { value: "success", label: "Done" }, { value: "failed", label: "Failed" }]} />
        <Choice label="Period" value={filters.days} options={PERIODS} onChange={(days) => change({ days })} />
        <Choice label="Order" value={filters.sort} onChange={(sort) => change({ sort })}
          options={[{ value: "desc", label: "Newest first" }, { value: "asc", label: "Oldest first" }]} />
      </div>
      <Loadable data={data} error={error} onRetry={reload}>
        {(log) => log.total ? (
          <>
            <Table label="Activity log" head={["Time", "Who", "What happened", "Result"]}>
              {log.items.map((item) => (
                <tr key={item.log_id}>
                  <td className="whitespace-nowrap px-4 py-3">{formatDateTime(item.timestamp)}</td>
                  <td className="px-4 py-3">
                    <p className="font-semibold text-slate-900">
                      {item.actor_name || item.actor_email || (item.actor ? "Name not saved" : "System")}
                      {item.actor_role ? <span className="font-normal text-slate-500"> · {roleLabels[item.actor_role] ?? item.actor_role}</span> : null}
                    </p>
                    {item.actor ? <p className="mt-0.5 break-all font-mono text-xs text-slate-500">{item.actor}</p> : null}
                  </td>
                  <td className="px-4 py-3">
                    {actionLabel(item.action)}
                    {typeof item.details?.reason === "string" ? <p className="mt-0.5 text-slate-500">{item.details.reason}</p> : null}
                  </td>
                  <td className="px-4 py-3"><Badge tone={item.status === "failed" ? "red" : "slate"}>{item.status === "failed" ? "Failed" : "Done"}</Badge></td>
                </tr>
              ))}
            </Table>
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-sm text-slate-600">
              <span>{(page - 1) * PAGE_SIZE + 1}–{(page - 1) * PAGE_SIZE + log.items.length} of {log.total}</span>
              <span className="flex gap-2">
                <Button type="button" variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button>
                <Button type="button" variant="secondary" disabled={page * PAGE_SIZE >= log.total} onClick={() => setPage(page + 1)}>Next</Button>
              </span>
            </div>
          </>
        ) : <p className="p-8 text-center text-sm text-slate-600">Nothing matches these filters.</p>}
      </Loadable>
      <p className="mt-4 text-sm leading-6 text-slate-600">
        Wrong-password attempts are not listed here. Supabase handles them before CardioXAI does, so check its Auth logs for those.
      </p>
    </Card>
  );
}
