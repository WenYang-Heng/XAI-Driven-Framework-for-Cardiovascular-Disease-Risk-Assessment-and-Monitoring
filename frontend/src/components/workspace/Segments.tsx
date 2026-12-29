/** One choice out of a few views of the same list, such as Pending and Reviewed. */
export function Segments<T extends string>({ label, value, options, onChange, disabled = false }: {
  /** Says what is being chosen, for screen readers. */
  label: string;
  value: T;
  options: { value: T; label: string; count?: number }[];
  onChange: (value: T) => void;
  disabled?: boolean;
}) {
  return (
    <div role="group" aria-label={label} className="flex w-fit max-w-full flex-wrap gap-1 rounded-xl bg-slate-200/60 p-1">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          disabled={disabled}
          onClick={() => onChange(option.value)}
          className={`flex min-h-10 items-center gap-2 rounded-lg px-4 text-sm font-semibold transition focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-200 ${
            option.value === value ? "bg-white text-slate-950 shadow-sm" : "text-slate-600 hover:text-slate-950"
          }`}
        >
          {option.label}
          {option.count === undefined ? null : <span className="font-normal text-slate-600">{option.count}</span>}
        </button>
      ))}
    </div>
  );
}
