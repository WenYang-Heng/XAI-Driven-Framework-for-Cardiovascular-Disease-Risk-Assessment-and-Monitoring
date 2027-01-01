type Answers = { earlier_heart_disease?: string | null; earlier_stroke?: string | null };

/** Earlier heart disease or a stroke, from the check-in. Undefined when it was not asked (older check-ins), so the plan asks. */
export function heartHistoryOf(checkIn?: Answers | null): boolean | undefined {
  const answers = [checkIn?.earlier_heart_disease, checkIn?.earlier_stroke];
  if (answers.includes("yes")) return true;
  return answers.every((answer) => answer === "no") ? false : undefined;
}
