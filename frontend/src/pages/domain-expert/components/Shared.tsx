import { useState, type FormEvent, type ReactNode } from 'react';
import { AlertCircle, AlertTriangle, CheckCircle2, ClipboardList, Info, Loader2 } from 'lucide-react';
import type { AssessmentDetail, ClinicalSafety, DataSource, RiskLevel } from '../types';
import { sourceLabels } from '../constants';
import { ageLabel, riskTone } from '../utils';
import { riskDisplay } from '../safety';
import { Badge } from '../../../components/ui/Badge';
import { Button } from '../../../components/ui/Button';
import { Card, CardHeader } from '../../../components/ui/Card';

export function MetricCard({
  icon: Icon,
  label,
  value,
  detail,
  tone = "cyan",
}: {
  icon: typeof ClipboardList;
  label: string;
  value: string;
  detail?: string;
  tone?: "cyan" | "purple" | "red" | "amber" | "green" | "slate";
}) {
  const colors = {
    cyan: "bg-cyan-50 text-cyan-600",
    purple: "bg-purple-50 text-purple-600",
    red: "bg-red-50 text-red-600",
    amber: "bg-amber-50 text-amber-600",
    green: "bg-emerald-50 text-emerald-600",
    slate: "bg-slate-100 text-slate-600",
  };

  return (
    <Card className="p-5">
      <div className="flex items-center gap-4">
        <div className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl ${colors[tone]}`}>
          <Icon className="h-6 w-6" />
        </div>
        <div className="min-w-0">
          <p className="text-sm text-slate-500">{label}</p>
          <p className="mt-1 text-lg font-bold text-slate-950">{value}</p>
          {detail ? <p className="text-xs text-slate-500">{detail}</p> : null}
        </div>
      </div>
    </Card>
  );
}

export function TextField({
  label,
  value,
  onChange,
  type = "text",
  unit,
  placeholder,
  helperText,
  validationMessage,
  validationTone,
  disabled = false,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: string;
  unit?: string;
  placeholder?: string;
  helperText?: ReactNode;
  validationMessage?: string;
  validationTone?: "error" | "warning";
  disabled?: boolean;
}) {
  const fieldTone = validationTone === "error"
    ? "border-red-300 bg-red-50/30 focus-within:border-red-400 focus-within:ring-red-100"
    : validationTone === "warning"
      ? "border-amber-300 bg-amber-50/30 focus-within:border-amber-400 focus-within:ring-amber-100"
      : "border-slate-200 bg-white focus-within:border-cyan-400 focus-within:ring-cyan-100";
  const messageTone = validationTone === "error" ? "text-red-700" : "text-amber-700";

  return (
    <label className="block">
      <span className="text-sm font-semibold text-slate-700">{label}</span>
      <div className={`mt-2 flex overflow-hidden rounded-2xl border focus-within:ring-4 ${fieldTone}`}>
        <input
          className="min-h-12 w-full bg-transparent px-4 text-sm font-medium text-slate-900 outline-none"
          type={type}
          // Otherwise the browser allows only whole steps, and pressing Enter after 8.4 is refused.
          step={type === "number" ? "any" : undefined}
          placeholder={placeholder}
          value={value}
          disabled={disabled}
          onChange={(event) => onChange(event.target.value)}
        />
        {unit ? (
          <span className="flex items-center border-l border-slate-100 px-3 text-xs font-semibold text-slate-400">
            {unit}
          </span>
        ) : null}
      </div>
      {helperText ? <div className="mt-2 text-xs font-medium leading-5 text-slate-500">{helperText}</div> : null}
      {validationMessage ? <p className={`mt-2 text-xs font-bold leading-5 ${messageTone}`}>{validationMessage}</p> : null}
    </label>
  );
}

export function SelectField({
  label,
  value,
  onChange,
  options,
  placeholder = "Select an option",
  helperText,
  validationMessage,
  disabled = false,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: [string, string][];
  placeholder?: string;
  helperText?: ReactNode;
  validationMessage?: string;
  disabled?: boolean;
}) {
  return (
    <label className="block">
      <span className="text-sm font-semibold text-slate-700">{label}</span>
      <select
        className={`mt-2 min-h-12 w-full rounded-2xl border px-4 text-sm font-medium text-slate-900 outline-none transition focus:ring-4 ${
          validationMessage
            ? "border-red-300 bg-red-50/30 focus:border-red-400 focus:ring-red-100"
            : "border-slate-200 bg-white focus:border-cyan-400 focus:ring-cyan-100"
        }`}
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="" disabled>
          {placeholder}
        </option>
        {options.map(([optionValue, labelText]) => (
          <option key={optionValue} value={optionValue}>
            {labelText}
          </option>
        ))}
      </select>
      {helperText ? <div className="mt-2 text-xs font-medium leading-5 text-slate-500">{helperText}</div> : null}
      {validationMessage ? <p className="mt-2 text-xs font-bold leading-5 text-red-700">{validationMessage}</p> : null}
    </label>
  );
}

const alertColors = {
  urgent: "border-red-300 bg-red-50 text-red-900",
  warning: "border-amber-300 bg-amber-50 text-amber-900",
  info: "border-slate-300 bg-slate-50 text-slate-800",
};

/** Guideline findings that take precedence over the model, shown above the result. */
export function SafetyAlerts({ safety }: { safety?: ClinicalSafety | null }) {
  if (!safety?.alerts.length) {
    return null;
  }
  return (
    <div role="alert" className="space-y-3">
      {safety.alerts.map((alert) => {
        const Icon = alert.severity === "info" ? Info : AlertTriangle;
        return (
          <div key={alert.code} className={`flex gap-3 rounded-2xl border px-5 py-4 text-sm leading-6 ${alertColors[alert.severity]}`}>
            <Icon className="mt-0.5 h-5 w-5 shrink-0" />
            <div>
              <p className="font-bold">{alert.title}</p>
              <p>{alert.message}</p>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function RiskPill({ level, score, safety, outcome }: {
  level?: RiskLevel | null;
  score?: number | null;
  safety?: ClinicalSafety | null;
  outcome?: AssessmentDetail["outcome"];
}) {
  if (!level) {
    return <Badge tone="slate">No assessment</Badge>;
  }
  const shown = riskDisplay(level, score, safety);
  return (
    <Badge tone={riskTone(shown.level)} className="whitespace-nowrap">
      {shown.text}
      {outcome === "cleveland_disease" ? " · Cleveland" : outcome === "unknown" ? " · Outcome unverified" : ""}
    </Badge>
  );
}

export function ReviewStatusBadge({ status }: { status?: string | null }) {
  if (status === "signed_off") {
    return <Badge tone="green">Signed off</Badge>;
  }
  if (status === "draft") {
    return <Badge tone="cyan">Draft review</Badge>;
  }
  return <Badge tone="amber">Needs review</Badge>;
}

export function SourceTag({
  source,
  daysOld,
  stale,
}: {
  source?: DataSource | null;
  daysOld?: number | null;
  stale?: boolean;
}) {
  if (!source) {
    return <span className="text-xs font-semibold text-red-600">Not recorded</span>;
  }
  const age = ageLabel(daysOld);
  return (
    <span className={`text-xs font-medium ${stale ? "text-amber-700" : "text-slate-500"}`}>
      {sourceLabels[source]}
      {age ? ` · ${age}` : ""}
      {stale ? " · out of date" : ""}
    </span>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  actionLabel,
  onAction,
}: {
  icon: typeof ClipboardList;
  title: string;
  description?: string;
  actionLabel?: string;
  onAction?: () => void;
}) {
  return (
    <Card className="p-8">
      <div className="mx-auto flex max-w-2xl flex-col items-center text-center">
        <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-cyan-50 text-cyan-700 ring-1 ring-cyan-100">
          <Icon className="h-7 w-7" />
        </div>
        <h3 className="mt-5 text-xl font-bold text-slate-950">{title}</h3>
        {description ? <p className="mt-3 max-w-xl text-sm leading-6 text-slate-500">{description}</p> : null}
        {actionLabel && onAction ? (
          <Button className="mt-6" onClick={onAction}>
            {actionLabel}
          </Button>
        ) : null}
      </div>
    </Card>
  );
}

/** Beside "Run assessment": what still stops it, by field label. */
export function FormStatus({ missing, toCorrect }: { missing: string[]; toCorrect: string[] }) {
  const problems = [["Missing", missing], ["Check", toCorrect]] as const;
  if (!missing.length && !toCorrect.length) {
    return <p className="flex items-center gap-2 text-sm font-semibold text-emerald-700"><CheckCircle2 className="h-4 w-4" />Ready</p>;
  }
  return problems.map(([label, fields]) => (fields.length ? (
    <p key={label} className="flex items-center gap-2 text-sm font-semibold text-red-700">
      <AlertTriangle className="h-4 w-4 shrink-0" />
      {`${label}: ${fields.join(", ")}`}
    </p>
  ) : null));
}

export function LoadingCard({ label = "Loading…" }: { label?: string }) {
  return (
    <Card className="flex items-center gap-3 p-6 text-sm font-semibold text-slate-600">
      <Loader2 className="h-5 w-5 animate-spin text-cyan-600" />
      {label}
    </Card>
  );
}

export function ErrorBanner({ message, details = [] }: { message: string; details?: string[] }) {
  const extra = details.filter((detail) => detail !== message);
  return (
    <div className="flex gap-3 rounded-2xl border border-red-100 bg-red-50 px-4 py-3 text-sm leading-6 text-red-800">
      <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" />
      <div>
        <p className="font-semibold">{message}</p>
        {extra.length ? (
          <ul className="mt-1 list-disc pl-5">
            {extra.map((detail) => <li key={detail}>{detail}</li>)}
          </ul>
        ) : null}
      </div>
    </div>
  );
}

/**
 * Asks why before a record is archived or marked as entered in error. Records are never deleted,
 * so the reason is what explains the change later (it is also written to the activity log).
 */
export function ReasonPanel({
  title,
  description,
  placeholder,
  confirmLabel,
  onConfirm,
  onCancel,
}: {
  title: string;
  description: string;
  placeholder: string;
  confirmLabel: string;
  onConfirm: (reason: string) => Promise<void>;
  onCancel: () => void;
}) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<{ message: string; details?: string[] } | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const tooShort = reason.trim().length < 3;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (tooShort) return;
    setIsSaving(true);
    setError(null);
    try {
      await onConfirm(reason.trim());
    } catch (caught) {
      setError(caught as { message: string; details?: string[] });
      setIsSaving(false);
    }
  }

  return (
    <Card className="mb-6 border-amber-200 p-6 print:hidden">
      <form onSubmit={submit}>
        <CardHeader title={title} subtitle={description} />
        <div className="mt-5">
          <TextField label="Reason" value={reason} onChange={setReason} placeholder={placeholder} />
        </div>
        {error ? <div className="mt-4"><ErrorBanner message={error.message} details={error.details} /></div> : null}
        <div className="mt-5 flex flex-wrap gap-3">
          <Button type="submit" disabled={tooShort || isSaving}>{isSaving ? "Saving…" : confirmLabel}</Button>
          <Button type="button" variant="ghost" onClick={onCancel} disabled={isSaving}>Cancel</Button>
        </div>
      </form>
    </Card>
  );
}
