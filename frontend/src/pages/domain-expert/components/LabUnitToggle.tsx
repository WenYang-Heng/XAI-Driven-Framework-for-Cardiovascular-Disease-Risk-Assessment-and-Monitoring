/** Small mg/dL ⇄ mmol/L switch for the lab fields. */
export function LabUnitToggle({ unit, onChange }: { unit: "mg/dL" | "mmol/L"; onChange: (unit: "mg/dL" | "mmol/L") => void }) {
  return (
    <div className="inline-flex rounded-2xl bg-slate-100 p-1 text-xs font-semibold">
      {(["mg/dL", "mmol/L"] as const).map((option) => (
        <button
          key={option}
          type="button"
          onClick={() => onChange(option)}
          className={`rounded-xl px-3 py-1.5 transition ${unit === option ? "bg-white text-slate-900 shadow-sm" : "text-slate-500"}`}
        >
          {option}
        </button>
      ))}
    </div>
  );
}
