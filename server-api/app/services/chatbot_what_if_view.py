"""What the chatbot shows and tells the AI about a what-if: the card, the chips and the prompt block.

Numbers come only from the simulator result. Display rules match the frontend (`risk-display`/`RiskHero`):
whole percentages rounded half up (as JavaScript's Math.round, not Python's round), "<1%" below half a percent,
changes in percentage points worked out from the shown whole percentages, never relative percentages.
"""

import math
from typing import Any

from app.models import (
    ChatbotChip,
    ChatbotWhatIf,
    ChatbotWhatIfChange,
    ChatbotWhatIfTurn,
    PatientAssessmentRequest,
    PatientSimulationResponse,
    PatientSimulationWarning,
)
from app.services import patient_model, score_card, tehran_what_if
from app.services.chatbot_what_if import CHOLESTEROL_CHIP, Chip, parse
from app.services.patient_targets import BMI_GOAL, CARD_CUT_OFFS, CHOLESTEROL_CUT_OFF, GLUCOSE_CUT_OFF, bmi_for, weight_for_bmi

LEVER_LABELS = {
    "smoking": "Stop smoking",
    "weight": "Weight",
    "blood_pressure": "Blood pressure",
    "cholesterol": "Cholesterol",
    "glucose": "Blood sugar",
}
DOCTOR_LABELS = {"blood_pressure": "stage 2 blood pressure", "glucose": "blood sugar"}
HABIT_LABELS = {
    "weight": "weight",
    "activity": "physical activity",
    "salt": "salt",
    "diet": "eating habits",
    "alcohol": "alcohol",
    "sleep": "sleep",
    "stress": "stress",
}
NOTE_TEXT = {
    "already_non_smoker": "The patient does not smoke, so there is nothing to change for smoking.",
    "glucose_with_doctor": "The patient has diagnosed diabetes: blood sugar is managed with their doctor, not changed here.",
    "bp_with_doctor": "The patient's bottom blood pressure number is 100 or more (stage 2): lowering it is done with their doctor.",
    "older_score": "The patient's latest assessment used an older score; ask them to retake the assessment.",
}


# ---------- numbers ----------


def whole(percentage: float) -> int:
    return math.floor(percentage + 0.5)


def percent_label(percentage: float) -> str:
    return "<1%" if percentage < 0.5 else f"{whole(percentage)}%"


def natural_frequency(percentage: float) -> str:
    return "Fewer than 1 out of 100 people" if percentage < 0.5 else f"About {whole(percentage)} out of 100 people"


def describe_change(from_percentage: float, to_percentage: float) -> tuple[str, int]:
    """Same wording as the frontend's describeChange: whole points from the shown figures."""
    exact = to_percentage - from_percentage
    if abs(exact) < 0.05:
        return "No change on this score", 0
    direction = -1 if exact < 0 else 1
    word = "lower" if direction < 0 else "higher"
    points = whole(to_percentage) - whole(from_percentage)
    if points == 0:
        return f"Less than 1 percentage point {word}", direction
    size = abs(points)
    return f"{size} percentage {'point' if size == 1 else 'points'} {word}", direction


# ---------- card ----------


def build_card(
    result: PatientSimulationResponse,
    warnings: list[PatientSimulationWarning],
    levers: dict[str, dict[str, Any]],
    assessment_id: str,
    notes: list[str],
    best_achievable_only: bool,
    unchanged: list[str] | None = None,
    assessed_at: str | None = None,
    worse: set[str] | None = None,
) -> ChatbotWhatIf:
    best = result.best_achievable  # None for the Tehran model
    tehran = result.prediction_source != "score_card"
    now = result.baseline.risk_percentage
    if best_achievable_only:
        target, target_band = best.risk_percentage, best.risk_category
    else:
        target, target_band = result.scenario.risk_percentage, result.scenario.risk_category
    change_text, direction = describe_change(now, target)
    changes = [] if best_achievable_only else [
        ChatbotWhatIfChange(
            lever=change.lever,
            label=change.label,
            from_value=change.from_value,
            to_value=change.to_value,
            # Rounded like now (simulator._percent), or a change that does nothing can look like a small rise.
            change_text=describe_change(now, round(change.risk_score_alone * 100, 1))[0],
            rank=change.rank,
            small_crossing=change.small_crossing,
            effect=change.effect,
            worse=change.lever in (worse or set()),
        )
        for change in sorted(result.changes, key=lambda change: change.rank)
    ]
    return ChatbotWhatIf(
        method=result.prediction_source,
        assessment_id=assessment_id,
        card_version=result.card_version,
        levers={} if best_achievable_only else levers,
        best_achievable_only=best_achievable_only,
        baseline_percentage=whole(now),
        scenario_percentage=whole(target),
        best_percentage=whole(best.risk_percentage) if best else None,
        baseline_label=percent_label(now),
        scenario_label=percent_label(target),
        best_label=percent_label(best.risk_percentage) if best else None,
        baseline_band=result.baseline.risk_category,
        scenario_band=target_band,
        best_band=best.risk_category if best else None,
        change_text=change_text,
        change_direction=direction,
        natural_frequency=natural_frequency(target),
        changes=changes,
        with_your_doctor=list(best.with_your_doctor) if best else [],
        small_crossings=[] if best_achievable_only else list(result.small_crossings),
        warnings=[warning for warning in warnings if warning.severity != "info"],
        # Measured for the score card only.
        high_band_caveat=not tehran and "high" in {result.baseline.risk_category, target_band},
        notes=notes,
        disclaimer=result.disclaimer,
        moved=moved_text(changes, cancel_out=direction == 0 if tehran else result.scenario.total_points == result.baseline.total_points, tehran=tehran) if len(changes) > 1 else [],
        unchanged=unchanged or [],
        assessed_at=assessed_at,
    )


# ---------- which changes move the score, and why the others do not ----------

MOVED_NAMES = {
    "smoking": "quitting smoking",
    "weight": "the change in weight",
    "blood_pressure": "the change in your bottom blood pressure number",  # the Tehran model reads the top one: moved_name
    "cholesterol": "the change in cholesterol",
    "glucose": "the change in blood sugar",
}


def moved_name(lever: str, tehran: bool) -> str:
    return "the change in blood pressure" if tehran and lever == "blood_pressure" else MOVED_NAMES[lever]


CATEGORY_ORDER = ("normal", "above_normal", "well_above_normal")
WEIGHT_ORDER = ("healthy", "overweight", "obese")


def _cholesterol_category(total: float) -> str:
    """The ranges of the check-in form (score_card)."""
    return "well_above_normal" if total >= 240 else "above_normal" if total >= 200 else "normal"


def _weight_group(bmi: float) -> str:
    return "obese" if bmi >= 30 else "overweight" if bmi >= CARD_CUT_OFFS["bmi"] else "healthy"


def _by_range(order: tuple[str, ...], before: str | None, after: str | None) -> int | None:
    """Two answers compared by range. Within one range the direction is not known."""
    if before not in order or after not in order or before == after:
        return None
    return 1 if order.index(after) > order.index(before) else -1


def health_direction(lever: str, baseline: PatientAssessmentRequest, scenario: PatientAssessmentRequest) -> int | None:
    """-1 for the better, 1 for the worse, None when what the patient entered does not tell. Only their own answers count: two
    numbers as numbers, a category by its range. The values the score puts in for a category or a missing answer
    (score_card.card_inputs) are not measurements. Same rule as the frontend's isWorse (fineTune.ts); tests/worse_cases.json."""
    if lever == "smoking":
        return -1
    if lever == "glucose" and baseline.fasting_glucose is not None and scenario.fasting_glucose is not None:
        return (scenario.fasting_glucose > baseline.fasting_glucose) - (scenario.fasting_glucose < baseline.fasting_glucose) or None
    if lever == "glucose":
        return _by_range(CATEGORY_ORDER, baseline.glucose_category, scenario.glucose_category)
    if lever == "cholesterol":
        exact = [item.total_cholesterol if item.cholesterol_input_type == "exact" else None for item in (baseline, scenario)]
        if None not in exact:
            return (exact[1] > exact[0]) - (exact[1] < exact[0]) or None
        ranges = [
            _cholesterol_category(number) if number is not None else item.cholesterol_category if item.cholesterol_input_type == "category" else None
            for number, item in zip(exact, (baseline, scenario))
        ]
        return _by_range(CATEGORY_ORDER, *ranges)
    if lever == "weight":
        before, after = [bmi_for(item.weight, item.height_cm) for item in (baseline, scenario)]  # not rounded, as in the frontend; the score rounds its own
        if before is not None and after is not None:
            # Below the goal, less is not better, and gaining up to it is not a bad thing.
            return 1 if after > max(before, BMI_GOAL) else -1 if after < before and before > BMI_GOAL else None
        groups = [_weight_group(bmi) if bmi is not None else item.weight_category for bmi, item in ((before, baseline), (after, scenario))]
        return _by_range(WEIGHT_ORDER, *groups)
    if baseline.bp_input_type != "exact":
        return None
    pairs = [(baseline.systolic_bp, scenario.systolic_bp), (baseline.diastolic_bp, scenario.diastolic_bp)]
    known = [(before, after) for before, after in pairs if before is not None and after is not None]
    if any(after > before for before, after in known):
        return 1
    return -1 if any(after < before for before, after in known) else None


def worse_changes(baseline: PatientAssessmentRequest, scenario: PatientAssessmentRequest) -> set[str]:
    """The changes that go the unhealthy way. The estimate may still fall when another change helps more."""
    return {lever for lever in LEVER_LABELS if health_direction(lever, baseline, scenario) == 1}


def moved_text(changes: list[ChatbotWhatIfChange], cancel_out: bool = False, tehran: bool = False) -> list[str]:
    """Which changes lower and which raise the estimate. The score card adds up fixed points per factor, and in the Tehran model
    every reading has one direction, so each change's own direction holds in the combined scenario too. The main sentence already covers a single change."""
    lines = []
    for verb, names in (
        ("lower", [moved_name(change.lever, tehran) for change in changes if change.effect < 0]),
        ("raise", [moved_name(change.lever, tehran) for change in changes if change.effect > 0]),
    ):
        if names:
            listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
            lines.append(f"{listed[0].upper()}{listed[1:]} {f'{verb}s' if len(names) == 1 else f'each {verb}'} your estimate.")
    if len(lines) == 2 and cancel_out:
        lines.append("Together they cancel out on this score.")
    return lines


STILL_HELPS = {
    "weight": "Losing weight still helps your blood pressure and your heart.",
    "blood_pressure": "Lower blood pressure still helps your heart.",
    "cholesterol": "Lower cholesterol still helps your heart.",
    "glucose": "Keeping blood sugar in a healthy range still helps your heart.",
}
NOT_HARMLESS = "That doesn't make the change harmless: the score is simpler than real life."
# What was entered does not tell whether the change is for the better.
CAN_MATTER = "It can still matter for your health."


def unchanged_reasons(
    result: PatientSimulationResponse, baseline: PatientAssessmentRequest, scenario: PatientAssessmentRequest, best_only: bool
) -> list[str]:
    """Why each change that left the score where it was did so. The score has a few fixed cut-offs; health does not."""
    if baseline.risk_model:
        return tehran_what_if.unchanged_reasons(result, baseline, scenario)
    now = result.baseline.risk_percentage
    target = result.best_achievable.risk_percentage if best_only else result.scenario.risk_percentage
    if best_only:
        same = abs(target - now) < 0.05
        return ["Every factor you can change is already on the better side of this score's cut-offs, so there is nothing lower to show."] if same else []
    if not result.changes:
        return ["That is already the value in your check-in, so nothing changes."]
    before, _ = score_card.card_inputs(baseline)
    reasons = [_unchanged_reason(change.lever, baseline, scenario, before) for change in result.changes if change.points_removed == 0]
    change_text, direction = describe_change(now, target)
    if direction and change_text.startswith("Less than 1"):
        reasons.append("The estimate does move a little, but by less than the rounding shows.")
    return reasons


def _unchanged_reason(lever: str, baseline: PatientAssessmentRequest, scenario: PatientAssessmentRequest, before: dict[str, Any]) -> str:
    if lever == "smoking":
        return (
            "This score only counts smoking 10 or more cigarettes a day, so stopping from fewer doesn't move the number. "
            "Quitting is still one of the best things you can do for your heart."
        )
    direction = health_direction(lever, baseline, scenario)
    health = NOT_HARMLESS if direction == 1 else STILL_HELPS[lever] if direction == -1 else CAN_MATTER
    if lever == "blood_pressure" and baseline.diastolic_bp == scenario.diastolic_bp:
        return f"This score only uses the bottom number, so changing the top number doesn't move it. {health}"
    if not _entered(lever, baseline):
        # "Yours is already below the cut-off" would be about a value we don't have.
        return f"This score only counts {COUNTED[lever]}, so this doesn't move the number. {health}"
    field = {"weight": "BMI", "blood_pressure": "diaBP", "cholesterol": "totChol", "glucose": "glucose"}[lever]
    low = before[field] < CARD_CUT_OFFS[CUT_OFF_KEYS[lever]]
    if lever == "weight":
        limit = f" (under {weight_for_bmi(CARD_CUT_OFFS['bmi'], baseline.height_cm):g} kg at your height)" if baseline.height_cm else ""
        rule = "Your BMI is already below 25, the only weight cut-off this score uses" if low else f"For weight, this score only changes when your BMI goes below 25{limit}"
    elif lever == "blood_pressure":
        rule = "Your bottom number is already below 100, the only blood pressure cut-off this score uses" if low else "For blood pressure readings, this score only changes when the bottom number goes below 100"
    elif lever == "cholesterol":
        rule = f"Your cholesterol is already below {CHOLESTEROL_CUT_OFF}, the only cholesterol cut-off this score uses" if low else f"For cholesterol, this score only changes when the total goes below {CHOLESTEROL_CUT_OFF}"
    else:
        rule = f"Your blood sugar is already below {GLUCOSE_CUT_OFF}, the only blood sugar cut-off this score uses" if low else f"For blood sugar, this score only changes when it goes below {GLUCOSE_CUT_OFF}"
    return f"{rule}, so this doesn't move the number. {health}"


COUNTED = {
    "weight": "a BMI of 25 or more",
    "blood_pressure": "a bottom number of 100 or more",
    "cholesterol": f"a total cholesterol of {CHOLESTEROL_CUT_OFF} or more",
    "glucose": f"a blood sugar of {GLUCOSE_CUT_OFF} or more",
}


def _entered(lever: str, baseline: PatientAssessmentRequest) -> bool:
    """Whether the check-in tells which side of the score's cut-off the patient is on."""
    if lever == "blood_pressure":
        return baseline.bp_input_type == "exact" and baseline.diastolic_bp is not None
    if lever == "cholesterol":
        return baseline.cholesterol_input_type != "unknown"
    return baseline.glucose_category != "unknown" if lever == "glucose" else score_card.body_mass_index(baseline) is not None


CUT_OFF_KEYS = {"weight": "bmi", "blood_pressure": "diastolic", "cholesterol": "cholesterol", "glucose": "glucose"}

MISSING_NAMES = {
    "cholesterol": "cholesterol",
    "diastolic_bp": "the bottom blood pressure number",
    "bmi": "height or weight",
    "glucose": "blood sugar",
    "hypertension_diagnosis": "whether you have been diagnosed with high blood pressure",
    "cigarettes_per_day": "how many cigarettes a day",
}


def missing_text(baseline: PatientAssessmentRequest) -> str | None:
    """Answers the score had to treat as "not raising your risk"."""
    if baseline.risk_model:
        return None  # every answer is given
    names = [MISSING_NAMES[key] for key in score_card.card_inputs(baseline)[1] if key in MISSING_NAMES]
    if not names:
        return None
    listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    return f"In that check-in, {listed} was not entered. The score counts that as not raising your risk, so your real estimate could be higher."


# ---------- chips ----------


def chip(item: Chip) -> ChatbotChip:
    """A what-if chip is sent with from_chip=true; an information question (e.g. about mQuit) is not."""
    return ChatbotChip(label=item.label, message=item.message, from_chip=parse(item.message) is not None)


def score_line_chips(baseline: PatientAssessmentRequest | None) -> list[ChatbotChip]:
    """One chip per changeable score rule that applies to the patient, then the best achievable."""
    if baseline.risk_model if baseline else patient_model.uses_tehran():
        return [chip(item) for item in tehran_what_if.chips(baseline)]
    items: list[Chip] = []
    if baseline is not None:
        inputs, _ = score_card.card_inputs(baseline)
        if inputs["cigsPerDay"] >= CARD_CUT_OFFS["cigarettes"]:
            items.append(Chip("Quit smoking", "What if I quit smoking?"))
        if inputs["diaBP"] >= CARD_CUT_OFFS["diastolic"]:
            items.append(Chip("Bottom BP number below 100 (with your doctor)", "What if my bottom blood pressure number drops below 100?"))
        if inputs["BMI"] >= CARD_CUT_OFFS["bmi"]:
            items.append(
                Chip("Score milestone: BMI below 25", "What if I reach BMI 24.9?")
                if baseline.height_cm
                else Chip("Reach a healthy weight", "What if I get to a healthy weight?")
            )
        if inputs["totChol"] >= CARD_CUT_OFFS["cholesterol"]:
            items.append(CHOLESTEROL_CHIP)
        if inputs["glucose"] >= CARD_CUT_OFFS["glucose"] and baseline.diabetes_history != "yes":
            items.append(Chip("Blood sugar out of the diabetes range", "What if my blood sugar is normal?"))
    items.append(Chip("See the best I could reach", "What's the best I could reach?"))
    return [chip(item) for item in items]


# Stack labels; the message stays the plain what-if (chips merge with the previous scenario via from_chip).
STACK_LABELS = {
    "smoking": "+ Quit smoking",
    "blood_pressure": "+ Bottom BP below 100",
    "weight": "+ Weight milestone",
    "cholesterol": f"+ {CHOLESTEROL_CHIP.label}",
    "glucose": "+ Blood sugar normal",
}
CHIP_LEVER = {
    "What if I quit smoking?": "smoking",
    "What if my bottom blood pressure number drops below 100?": "blood_pressure",
    "What if I reach BMI 24.9?": "weight",
    "What if I get to a healthy weight?": "weight",
    CHOLESTEROL_CHIP.message: "cholesterol",
    "What if my blood sugar is normal?": "glucose",
    "What if I reach my blood pressure target?": "blood_pressure",
}


def follow_up_chips(baseline: PatientAssessmentRequest, card: ChatbotWhatIf) -> list[ChatbotChip]:
    """After a card: stack another changeable rule that is not in the scenario yet, then two questions."""
    stacked = []
    for item in score_line_chips(baseline):
        lever = CHIP_LEVER.get(item.message)
        if lever and lever not in card.levers and not card.best_achievable_only:
            stacked.append(ChatbotChip(label=f"+ {item.label}" if baseline.risk_model else STACK_LABELS[lever], message=item.message, from_chip=True))
    questions = [
        ChatbotChip(label="Which change should I start with?", message="Which change should I start with?", from_chip=False),
        ChatbotChip(label="How do I get there?", message="How do I get there?", from_chip=False),
    ]
    best = [] if card.best_achievable_only or baseline.risk_model else [ChatbotChip(label="See the best I could reach", message="What's the best I could reach?", from_chip=True)]
    return (stacked[:2] + best + questions)[:5]


# ---------- AI prompt block ----------


def first_step(changes: list[ChatbotWhatIfChange]) -> ChatbotWhatIfChange:
    """The change to work on first: the biggest effect among the healthy ones."""
    return next((change for change in changes if not change.worse), changes[0])


# ---------- a question about the last scenario ----------

GOALS = {
    "smoking": "stopping smoking",
    "weight": "reaching and keeping a healthy weight",
    "blood_pressure": "reaching a healthy blood pressure",
    "cholesterol": "lowering cholesterol",
    "glucose": "keeping blood sugar in a healthy range",
}


def score_line_levers(baseline: PatientAssessmentRequest) -> dict[str, dict[str, Any]]:
    """Every changeable score rule that applies to the patient, as one scenario (what "the best I could reach" stands for)."""
    levers: dict[str, dict[str, Any]] = {}
    for item in score_line_chips(baseline):
        if item.message in CHIP_LEVER and (parsed := parse(item.message)):
            levers.update(parsed.levers)
    return levers


def why_text(card: ChatbotWhatIf) -> str:
    """Which changes moved the estimate and why the others did not, for "why?"."""
    tehran = card.method != "score_card"
    lines = [*moved_text(card.changes, cancel_out=card.change_direction == 0, tehran=tehran), *card.unchanged]
    if tehran:
        return tehran_what_if.why_text(card.changes, lines if len(card.changes) > 1 or card.unchanged else [])
    listed = "\n".join(f"- {line}" for line in lines)
    return f"This score adds points for a few risk factors, each with a fixed cut-off. Only a change that crosses one moves your estimate.\n\n{listed}".strip()


def which_first_text(card: ChatbotWhatIf) -> str:
    """The change with the biggest effect on its own, for "which change should I start with?"."""
    helpful = [change for change in card.changes if change.effect < 0]
    if not helpful:
        return "None of these changes moves your estimate, but healthy habits still help your heart. Pick the one that feels easiest to keep up." if card.method != "score_card" else "None of these changes moves this score, but healthy habits still help your heart. Pick the one that feels easiest to keep up."
    top = [change for change in helpful if change.change_text == helpful[0].change_text]
    size = helpful[0].change_text.lower()
    names = [moved_name(change.lever, card.method != "score_card") for change in top]
    if len(names) == 1:
        return f"For this estimate, start with {names[0]}. On its own it makes your estimate {size}." if card.method != "score_card" else f"On this score, start with {names[0]}. On its own it makes your estimate {size}."
    return f"On this score, {', '.join(names[:-1])} and {names[-1]} make the same difference on their own (each {size}), so start with the one that feels easiest to keep up."


def advice_request(turn: ChatbotWhatIfTurn, card: ChatbotWhatIf, other_questions: list[str] | None = None) -> str:
    """What the AI is asked when there is a card. The patient's own words ("what if I also...") ask about the score, which
    the app has answered, and can point at a scenario the AI does not see."""
    topics = [f"avoiding a rise in {c.label.lower()}" if c.worse else c.label.lower() for c in card.changes]
    topics += [HABIT_LABELS[habit] for habit in turn.unscored]
    request = f"Give me practical advice on: {', '.join(topics) or 'lowering my heart risk'}."
    return f"{request} Also answer this: {' '.join(other_questions)}" if other_questions else request


def prompt_block(turn: ChatbotWhatIfTurn, card: ChatbotWhatIf | None, other_questions: bool = False) -> str:
    """The what-if facts for the single AI call, in words. With a card the AI only advises: the app has already written the
    numbers, which way the estimate moves and which changes moved it, so none of that is passed on."""
    lines: list[str] = []
    if card is not None:
        lines.append("WHAT-IF ADVICE (the app has already told the patient the result and which changes move the score):")
        if card.best_achievable_only:
            lines.append("- The patient asked about improving every factor they can change.")
            if card.with_your_doctor:
                lines.append("- Worked on with their doctor: " + ", ".join(DOCTOR_LABELS.get(item, item) for item in card.with_your_doctor) + ".")
        elif card.changes:
            lines.append("- Changes to advise on: " + "; ".join(f"{c.label}: {c.from_value} -> {c.to_value}" + (" (NOT a goal: advise how to avoid it)" if c.worse else "") for c in card.changes))
            lines.append(f"- One next step for: {first_step(card.changes).label}.")
        if card.warnings:
            lines.append("- Safety cautions: " + "; ".join(w.title for w in card.warnings) + ".")
        lines.append("- Write only about health and habits. Do not mention the estimate or the score, or whether a change counts towards it.")
        lines.append("- Reply in 2-3 short sentences" + (", then answer the other question in 1-2 more." if other_questions else "."))
    else:
        lines.append(f"WHAT-IF STATUS: {turn.status}. Do not quote any risk number or percentage.")
        lines.append(
            {
                "unscored": "- The habits asked about are not measured by the score: give brief guideline-based advice with citations, say the score does not include them, and mention the chips for changes that do affect the score.",
                "clarify": "- The request was unclear or not possible. Ask one short question; the chips below offer clear options.",
                "no_assessment": "- There is no current assessment to start from. Ask the patient to take (or retake) the risk assessment first.",
                "unavailable": "- The estimate can't be worked out right now. Say so calmly and suggest trying again in a few minutes.",
                "no_change": "- Nothing on the score changes; explain why using the notes.",
            }[turn.status]
        )
    if turn.explanations:
        lines.append("- Left out of the estimate; the chat shows this too, so agree with it and never contradict it: " + " ".join(turn.explanations))
    if turn.unscored:
        lines.append("- Not measured by this score: " + ", ".join(HABIT_LABELS[habit] for habit in turn.unscored) + " (guideline advice only, no number).")
    if turn.salt_substitute:
        lines.append("- Salt substitutes are not recommended in this app: say so clearly.")
    for note in turn.notes:
        if note in NOTE_TEXT:
            lines.append("- " + NOTE_TEXT[note])
    if turn.chips and card is None:
        lines.append("- Chips shown under your reply: " + "; ".join(item.label for item in turn.chips) + ".")
    return "\n".join(lines)
