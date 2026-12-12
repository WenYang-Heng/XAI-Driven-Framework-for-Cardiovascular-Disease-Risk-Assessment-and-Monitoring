import type { ReactNode } from "react";
import { Check } from "lucide-react";
import type { ReasonCode } from "../reviewsApi";
import { REASON_CODES } from "./reviewLabels";

/** Multi-line text with a label and an optional character count. */
export function TextArea({
  label,
  value,
  onChange,
  maxLength,
  rows = 3,
  hint,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  maxLength?: number;
  rows?: number;
  hint?: ReactNode;
  placeholder?: string;
}) {
  return (
    <label className="block">
      <span className="flex items-baseline justify-between gap-2 text-sm font-semibold text-slate-700">
        {label}
        {maxLength ? (
          <span className="text-xs font-medium text-slate-400">
            {value.length}/{maxLength}
          </span>
        ) : null}
      </span>
      <textarea
        className="mt-2 w-full rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm leading-6 text-slate-900 outline-none focus:border-cyan-400 focus:ring-4 focus:ring-cyan-100"
        rows={rows}
        maxLength={maxLength}
        value={value}
        placeholder={placeholder}
        onChange={(event) => onChange(event.target.value)}
      />
      {hint ? <span className="mt-1 block text-xs leading-5 text-slate-500">{hint}</span> : null}
    </label>
  );
}

/** A pill that toggles on and off (aria-pressed). */
export function ToggleChip({
  pressed,
  onToggle,
  children,
  disabled,
}: {
  pressed: boolean;
  onToggle: () => void;
  children: ReactNode;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      disabled={disabled}
      onClick={onToggle}
      className={`inline-flex min-h-9 items-center gap-1.5 rounded-full px-3 text-sm font-semibold ring-1 transition focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 disabled:opacity-50 ${
        pressed ? "bg-cyan-600 text-white ring-cyan-600" : "bg-white text-slate-700 ring-slate-200 hover:bg-slate-50"
      }`}
    >
      {pressed ? <Check aria-hidden="true" className="h-3.5 w-3.5" /> : null}
      {children}
    </button>
  );
}

/** The five reason codes (the accuracy dataset) as toggle chips, plus an optional comment. */
export function ReasonCodesField({
  codes,
  onCodes,
  comment,
  onComment,
  required,
  showMissing,
}: {
  codes: ReasonCode[];
  onCodes: (codes: ReasonCode[]) => void;
  comment: string;
  onComment: (comment: string) => void;
  required: boolean;
  /** Show the "pick at least one" message (after a save attempt). */
  showMissing: boolean;
}) {
  const toggle = (code: ReasonCode) => onCodes(codes.includes(code) ? codes.filter((entry) => entry !== code) : [...codes, code]);
  return (
    <fieldset className="grid gap-3">
      <legend className="text-sm font-semibold text-slate-700">
        Why? {required ? <span className="font-medium text-slate-500">(pick at least one)</span> : <span className="font-medium text-slate-500">(optional)</span>}
      </legend>
      <div className="flex flex-wrap gap-2">
        {REASON_CODES.map(({ code, label }) => (
          <ToggleChip key={code} pressed={codes.includes(code)} onToggle={() => toggle(code)}>
            {label}
          </ToggleChip>
        ))}
      </div>
      {showMissing && required && !codes.length ? (
        <p role="alert" className="text-xs font-bold text-red-700">
          Pick at least one reason.
        </p>
      ) : null}
      <TextArea label="Comment (optional)" value={comment} onChange={onComment} maxLength={1000} rows={2} />
    </fieldset>
  );
}

/** Issues from a rejected save (422), listed under the form. */
export function IssueList({ message, issues }: { message: string; issues: string[] }) {
  return (
    <div role="alert" className="rounded-2xl border border-red-100 bg-red-50 px-4 py-3 text-sm leading-6 text-red-800">
      <p className="font-semibold">{message}</p>
      {issues.length ? (
        <ul className="mt-1 list-disc pl-5">
          {issues.map((issue) => (
            <li key={issue}>{issue}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
