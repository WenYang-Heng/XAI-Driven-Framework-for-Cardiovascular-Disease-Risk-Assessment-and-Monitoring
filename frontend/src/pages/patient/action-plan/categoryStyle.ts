import {
  Armchair,
  Candy,
  Fish,
  Moon,
  Pill,
  ShieldAlert,
  Siren,
  UtensilsCrossed,
  Wind,
  Dumbbell,
  Repeat2,
  Salad,
  CigaretteOff,
  ClipboardList,
  Droplets,
  Footprints,
  HeartPulse,
  Leaf,
  Scale,
  Stethoscope,
  WineOff,
  type LucideIcon,
} from "lucide-react";

import type { Pillar } from "./types";

/** Icon, colour and name for each health area, so a card's topic is recognisable at a glance. */
export type CategoryStyle = {
  label: string;
  icon: LucideIcon;
  /** Icon tile: tinted background, icon colour and ring. */
  tile: string;
};

const CATEGORY_STYLES: Record<string, CategoryStyle> = {
  high_risk: { label: "Check-up", icon: Stethoscope, tile: "bg-rose-50 text-rose-600 ring-rose-100" },
  blood_pressure: { label: "Blood pressure", icon: HeartPulse, tile: "bg-red-50 text-red-600 ring-red-100" },
  smoking: { label: "Smoking", icon: CigaretteOff, tile: "bg-orange-50 text-orange-600 ring-orange-100" },
  cholesterol: { label: "Cholesterol", icon: Droplets, tile: "bg-amber-50 text-amber-600 ring-amber-100" },
  glucose: { label: "Blood sugar", icon: Candy, tile: "bg-violet-50 text-violet-600 ring-violet-100" },
  activity: { label: "Activity", icon: Footprints, tile: "bg-emerald-50 text-emerald-600 ring-emerald-100" },
  weight: { label: "Weight", icon: Scale, tile: "bg-teal-50 text-teal-600 ring-teal-100" },
  alcohol: { label: "Alcohol", icon: WineOff, tile: "bg-indigo-50 text-indigo-600 ring-indigo-100" },
  missing_inputs: { label: "Health values", icon: ClipboardList, tile: "bg-sky-50 text-sky-600 ring-sky-100" },
  bp_urgent: { label: "See a doctor", icon: Siren, tile: "bg-red-100 text-red-700 ring-red-200" },
  activity_safety: { label: "Activity safety", icon: ShieldAlert, tile: "bg-rose-50 text-rose-600 ring-rose-100" },
  medicine_adherence: { label: "Medicines", icon: Pill, tile: "bg-blue-50 text-blue-600 ring-blue-100" },
  healthy_plate: { label: "Healthy plate", icon: UtensilsCrossed, tile: "bg-lime-50 text-lime-700 ring-lime-100" },
  fish: { label: "Fish", icon: Fish, tile: "bg-cyan-50 text-cyan-700 ring-cyan-100" },
  strength: { label: "Muscle strength", icon: Dumbbell, tile: "bg-emerald-50 text-emerald-700 ring-emerald-100" },
  sitting: { label: "Less sitting", icon: Armchair, tile: "bg-teal-50 text-teal-700 ring-teal-100" },
  sleep: { label: "Sleep", icon: Moon, tile: "bg-indigo-50 text-indigo-600 ring-indigo-100" },
  stress: { label: "Stress", icon: Wind, tile: "bg-purple-50 text-purple-600 ring-purple-100" },
};

const GENERAL: CategoryStyle = { label: "Healthy habits", icon: Leaf, tile: "bg-lime-50 text-lime-700 ring-lime-100" };

export function categoryStyle(factorKey: string): CategoryStyle {
  return CATEGORY_STYLES[factorKey] ?? GENERAL;
}

/** "Also helps with: Cholesterol, Blood sugar" for an action that covers other risk factors too; null if none. */
export function alsoHelpsWithText(factorKeys: string[] | undefined): string | null {
  const labels = [...new Set((factorKeys ?? []).map((key) => categoryStyle(key).label))];
  return labels.length ? `Also helps with: ${labels.join(", ")}` : null;
}

export type PillarStyle = {
  label: string;
  icon: LucideIcon;
  /** Tinted tile for the pillar icon. */
  tile: string;
  /** Icon colour on its own (e.g. the active tab). */
  text: string;
  /** Ring/bar colour for the pillar's progress. */
  stroke: string;
  bar: string;
};

/** The plan's three pillars, in display order. */
export const PILLAR_STYLES: Record<Pillar, PillarStyle> = {
  exercise: { label: "Exercise", icon: Dumbbell, tile: "bg-emerald-50 text-emerald-600 ring-emerald-100", text: "text-emerald-600", stroke: "stroke-emerald-500", bar: "bg-emerald-500" },
  diet: { label: "Diet", icon: Salad, tile: "bg-amber-50 text-amber-600 ring-amber-100", text: "text-amber-600", stroke: "stroke-amber-500", bar: "bg-amber-500" },
  habits: { label: "Habits", icon: Repeat2, tile: "bg-violet-50 text-violet-600 ring-violet-100", text: "text-violet-600", stroke: "stroke-violet-500", bar: "bg-violet-500" },
};

export const PILLAR_ORDER: Pillar[] = ["exercise", "diet", "habits"];
