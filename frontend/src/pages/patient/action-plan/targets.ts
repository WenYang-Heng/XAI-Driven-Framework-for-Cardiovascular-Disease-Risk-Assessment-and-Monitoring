/**
 * Clinical goals, score-card cut-offs and "How to reach your targets" guidance for patient pages.
 * Server copy: server-api/app/services/patient_targets.py (a test keeps the two in step).
 *
 * The clinical goal is what the patient aims for; the card cut-off is the "score milestone" where a line of
 * the 8-rule score switches off. They differ on purpose: real risk falls gradually towards the goal.
 */

/** Card cut-offs (server-ml `score_cards/framingham.json`, 8-rule patient card). Cholesterol is in mg/dL; show it with cholesterolText. */
export const CARD_CUT_OFFS = {
  diastolic: 100,
  bmi: 25,
  cholesterol: 200,
};

/** Malaysian BMI goal (below 23 kg/m²); the card's own cut-off is 25. */
export const BMI_GOAL = 23;

export type BpTarget = {
  systolic: number;
  diastolic: number;
  label: string;
  /** Short source note shown under the track. */
  source: string;
};

/**
 * BP target picked from what the intake knows (age, diabetes). Heart, kidney and stroke history are not
 * asked, so the general target is shown with "your doctor may set a lower one".
 *
 * Checked in the Malaysian Hypertension CPG 2018 PDF: below 140/90 under age 80 (section 5.1c, p.45),
 * below 140/80 with diabetes (p.62). The CPG's below 150/90 from age 80 (p.45) is not applied here.
 */
export function bpTargetFor(diabetesHistory: string): BpTarget {
  if (diabetesHistory === "yes") {
    return {
      systolic: 140,
      diastolic: 80,
      label: "below 140/80",
      source: "Target for people with diabetes (Malaysian Hypertension CPG 2018, p.62). Your doctor may set a lower one.",
    };
  }
  return {
    systolic: 140,
    diastolic: 90,
    label: "below 140/90",
    source: "Target for most adults under 80 (Malaysian Hypertension CPG 2018, p.45). Your doctor may set a lower one.",
  };
}

export function bmiFor(weightKg: number, heightCm: number | null) {
  if (!heightCm) return null;
  return weightKg / (heightCm / 100) ** 2;
}

/** Weight (kg) for a BMI at a height; rounded down so the weight is just below the BMI. */
export function weightForBmi(bmi: number, heightCm: number) {
  return Math.floor(bmi * (heightCm / 100) ** 2 * 10) / 10;
}

export type GuidanceTopic = "weight" | "eating" | "salt" | "alcohol" | "activity" | "sleep" | "stress" | "smoking";

export type Guidance = {
  topic: GuidanceTopic;
  title: string;
  body: string;
  /** Effect on BP from the guideline, when one is given (verified figures only). */
  effect?: string;
  source?: string;
};

/**
 * Layer 2: habits the score does not measure. They change no number on the page.
 * Only figures checked against the Malaysian Hypertension CPG 2018 index carry an effect line.
 * The salt figure (−7.8/2.7 mmHg in Asians, section 4.2) is left out until it is checked in the PDF.
 */
export const GUIDANCE: Guidance[] = [
  {
    topic: "weight",
    title: "Lose weight gradually",
    body: "Losing even a few kilograms can lower blood pressure. Aim for a steady loss through eating and activity.",
    effect: "About 4.5/3.2 mmHg lower for every 4 kg lost",
    source: "Malaysian Hypertension CPG 2018, p.39",
  },
  {
    topic: "eating",
    title: "Eat more vegetables, fruit and whole grains",
    body: "A diet rich in vegetables, fruit, whole grains and low-fat dairy, with less saturated fat, can lower blood pressure.",
    effect: "About 4.26/2.38 mmHg lower on average, up to 11/6 mmHg in people with high blood pressure",
    source: "Malaysian Hypertension CPG 2018, p.40",
  },
  {
    topic: "salt",
    title: "Cut down on salt",
    body: "Aim for less than 5 g of salt a day (about one teaspoon), including sauces, soups and processed food. Do not use salt substitutes.",
    source: "Malaysian Hypertension CPG 2018",
  },
  {
    topic: "alcohol",
    title: "Drink less alcohol",
    body: "If you drink, cutting down helps lower blood pressure.",
    effect: "About 3.3/2 mmHg lower",
    source: "Malaysian Hypertension CPG 2018, p.40",
  },
  {
    topic: "activity",
    title: "Move more",
    body: "Build up to at least 150 minutes a week of moderate activity, such as brisk walking. Check with your doctor first if you have chest pain or very high blood pressure.",
    source: "Malaysian Hypertension CPG 2018",
  },
  {
    topic: "sleep",
    title: "Sleep well",
    body: "Aim for regular, good-quality sleep. Tell your doctor if you snore loudly or feel very sleepy in the day.",
  },
  {
    topic: "stress",
    title: "Manage stress",
    body: "Regular breaks, activity and talking to someone you trust can help you keep up healthy habits.",
  },
  {
    topic: "smoking",
    title: "Get help to quit smoking",
    body: "Free support is available through mQuit services at government clinics. Quitting lowers your risk even if you smoke fewer than 10 a day.",
  },
];
