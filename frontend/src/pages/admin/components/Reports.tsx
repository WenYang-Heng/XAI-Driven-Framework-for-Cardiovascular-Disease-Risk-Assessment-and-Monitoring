import { useState } from "react";
import { Download, Printer } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { Card } from "../../../components/ui/Card";
import { Notice } from "../../../components/ui/Notice";
import { reportCsv } from "../summaries";
import type { Report } from "../types";
import { adminRequest } from "../useAdminData";
import { ActivityContent } from "./Activity";
import { DriftContent } from "./Drift";
import { FairnessContent } from "./Fairness";
import { Choice, PERIODS, formatDateTime } from "./parts";
import { PerformanceContent } from "./Performance";

function download(report: Report) {
  // The mark at the start makes Excel read the file as UTF-8.
  const url = URL.createObjectURL(new Blob(["\uFEFF", reportCsv(report)], { type: "text/csv;charset=utf-8" }));
  const link = Object.assign(document.createElement("a"), { href: url, download: `cardioxai-monitoring-${report.generated_at.slice(0, 10)}.csv` });
  link.click();
  URL.revokeObjectURL(url);
}

export function Reports() {
  const [days, setDays] = useState(30);
  const [report, setReport] = useState<Report | null>(null);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");

  async function make() {
    setWorking(true);
    setError("");
    try {
      setReport(await adminRequest<Report>("reports", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ days }),
      }));
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "The report could not be made.");
    } finally {
      setWorking(false);
    }
  }

  return (
    <div className="space-y-6">
      <Card className="flex flex-wrap items-center gap-4 p-6 print:hidden">
        <Choice label="Period" value={days} options={PERIODS} onChange={setDays} />
        <Button type="button" onClick={make} disabled={working}>{working ? "Making report…" : "Make report"}</Button>
        {report ? (
          <>
            <Button type="button" variant="secondary" onClick={() => window.print()}><Printer className="h-4 w-4" aria-hidden="true" /> Print or save as PDF</Button>
            <Button type="button" variant="secondary" onClick={() => download(report)}><Download className="h-4 w-4" aria-hidden="true" /> Download CSV</Button>
          </>
        ) : null}
      </Card>
      {error ? <Notice tone="danger" role="alert">{error}</Notice> : null}
      {report ? <ReportDocument report={report} /> : (
        <p className="text-sm text-slate-600">One report with assessment activity, model performance, fairness and input drift. It holds totals only, with no patient details.</p>
      )}
    </div>
  );
}

function ReportDocument({ report }: { report: Report }) {
  const sections = [
    ["Assessment activity", <ActivityContent data={report.overview} />],
    ["Model performance", report.performance ? <PerformanceContent data={report.performance} /> : null],
    ["Fairness", report.fairness ? <FairnessContent data={report.fairness} /> : null],
    ["Input drift", report.drift ? <DriftContent data={report.drift} /> : null],
  ] as const;
  return (
    <article className="space-y-8">
      <header>
        <h2 className="text-xl font-bold text-slate-950">CardioXAI monitoring report</h2>
        <p className="mt-1 text-sm text-slate-600">Made {formatDateTime(report.generated_at)}. Covers the last {report.days} days.</p>
      </header>
      {sections.map(([title, content]) => (
        <section key={title}>
          <h3 className="mb-4 text-lg font-bold text-slate-950">{title}</h3>
          {content ?? <Notice tone="warning">Not available: the model service was not responding when this report was made.</Notice>}
        </section>
      ))}
      <p className="text-sm text-slate-600">Estimates support clinical decisions. They are not a diagnosis.</p>
    </article>
  );
}
