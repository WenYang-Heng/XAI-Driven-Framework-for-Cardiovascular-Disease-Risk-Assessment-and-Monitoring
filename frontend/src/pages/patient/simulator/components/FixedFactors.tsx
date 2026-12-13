import { Lock } from "lucide-react";
import type { FixedInputs, SimulationCardLine } from "../simulatorApi";

const DIABETES_LABELS: Record<string, string> = {
  yes: "Diagnosed with diabetes",
  prediabetes: "Prediabetes",
  no: "No diabetes diagnosis",
};

/**
 * Locked, muted summary of what the simulator cannot change: sex, age, a hypertension diagnosis
 * (card lines) and diabetes history (fixed in every scenario). Points are never shown to patients.
 */
export function FixedFactors({ fixed, lines }: { fixed: FixedInputs; lines: SimulationCardLine[] }) {
  const byField = new Map(lines.map((line) => [line.field, line]));
  const ageLine = byField.get("age");
  const hypertension = byField.get("prevalentHyp");

  const items: { label: string; raises: boolean | null }[] = [
    { label: fixed.sex === "male" ? "Male" : "Female", raises: byField.get("male")?.baseline_applies ?? null },
    {
      label: ageLine?.baseline_applies ? `Age ${fixed.age} (50 or older)` : `Age ${fixed.age} (under 50)`,
      raises: ageLine?.baseline_applies ?? null,
    },
    {
      label:
        fixed.diagnosedHypertension === "yes"
          ? "Diagnosed with high blood pressure"
          : fixed.diagnosedHypertension === "no"
            ? "No high blood pressure diagnosis"
            : "High blood pressure diagnosis not known",
      raises: hypertension?.baseline_applies ?? null,
    },
    { label: DIABETES_LABELS[fixed.diabetesHistory] ?? "Diabetes history not known", raises: null },
  ];

  return (
    <section className="grid gap-3 rounded-[20px] border border-slate-200 bg-slate-50 p-4" aria-label="Factors you cannot change here">
      <h3 className="flex items-center gap-2 text-sm font-bold text-slate-700">
        <Lock aria-hidden="true" className="h-4 w-4 text-slate-400" />
        Stays the same in every scenario
      </h3>
      <ul className="flex flex-wrap gap-2">
        {items.map((item) => (
          <li
            key={item.label}
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 py-1 text-xs font-semibold text-slate-600"
          >
            {item.label}
            {item.raises ? <span className="font-normal text-slate-400">· raises the score</span> : null}
          </li>
        ))}
      </ul>
      {fixed.diagnosedHypertension === "yes" ? (
        <p className="text-xs leading-5 text-slate-500">
          The diagnosis stays on the score even when your blood pressure is well controlled, but keeping it under control
          still lowers your real-world risk of a heart attack or stroke.
        </p>
      ) : null}
      {fixed.diabetesHistory === "yes" ? (
        <p className="text-xs leading-5 text-slate-500">Diabetes is managed with your doctor; see Blood sugar below.</p>
      ) : null}
    </section>
  );
}
