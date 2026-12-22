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
from app.services import score_card
from app.services.chatbot_what_if import Chip, parse
from app.services.patient_targets import CARD_CUT_OFFS

LEVER_LABELS = {
    "smoking": "Stop smoking",
    "weight": "Weight",
    "blood_pressure": "Blood pressure",
    "cholesterol": "Cholesterol",
    "glucose": "Blood sugar",
}
DOCTOR_LABELS = {"blood_pressure": "stage 2 blood pressure", "glucose": "blood sugar"}
HABIT_LABELS = {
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
) -> ChatbotWhatIf:
    best = result.best_achievable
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
            change_text=describe_change(now, change.risk_score_alone * 100)[0],
            rank=change.rank,
            small_crossing=change.small_crossing,
        )
        for change in sorted(result.changes, key=lambda change: change.rank)
    ]
    return ChatbotWhatIf(
        assessment_id=assessment_id,
        card_version=result.card_version,
        levers={} if best_achievable_only else levers,
        best_achievable_only=best_achievable_only,
        baseline_percentage=whole(now),
        scenario_percentage=whole(target),
        best_percentage=whole(best.risk_percentage),
        baseline_label=percent_label(now),
        scenario_label=percent_label(target),
        best_label=percent_label(best.risk_percentage),
        baseline_band=result.baseline.risk_category,
        scenario_band=target_band,
        best_band=best.risk_category,
        change_text=change_text,
        change_direction=direction,
        natural_frequency=natural_frequency(target),
        changes=changes,
        with_your_doctor=list(best.with_your_doctor),
        small_crossings=[] if best_achievable_only else list(result.small_crossings),
        warnings=[warning for warning in warnings if warning.severity != "info"],
        high_band_caveat="high" in {result.baseline.risk_category, target_band},
        notes=notes,
        disclaimer=result.disclaimer,
    )


# ---------- chips ----------


def chip(item: Chip) -> ChatbotChip:
    """A what-if chip is sent with from_chip=true; an information question (e.g. about mQuit) is not."""
    return ChatbotChip(label=item.label, message=item.message, from_chip=parse(item.message) is not None)


def score_line_chips(baseline: PatientAssessmentRequest | None) -> list[ChatbotChip]:
    """One chip per changeable score rule that applies to the patient, then the best achievable."""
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
            items.append(Chip("Cholesterol below 200 mg/dL", "What if my cholesterol drops below 200?"))
        if inputs["glucose"] >= CARD_CUT_OFFS["glucose"] and baseline.diabetes_history != "yes":
            items.append(Chip("Blood sugar out of the diabetes range", "What if my blood sugar is normal?"))
    items.append(Chip("See the best I could reach", "What's the best I could reach?"))
    return [chip(item) for item in items]


# Stack labels; the message stays the plain what-if (chips merge with the previous scenario via from_chip).
STACK_LABELS = {
    "smoking": "+ Quit smoking",
    "blood_pressure": "+ Bottom BP below 100",
    "weight": "+ Weight milestone",
    "cholesterol": "+ Cholesterol below 200",
    "glucose": "+ Blood sugar normal",
}
CHIP_LEVER = {
    "What if I quit smoking?": "smoking",
    "What if my bottom blood pressure number drops below 100?": "blood_pressure",
    "What if I reach BMI 24.9?": "weight",
    "What if I get to a healthy weight?": "weight",
    "What if my cholesterol drops below 200?": "cholesterol",
    "What if my blood sugar is normal?": "glucose",
}


def follow_up_chips(baseline: PatientAssessmentRequest, card: ChatbotWhatIf) -> list[ChatbotChip]:
    """After a card: stack another changeable rule that is not in the scenario yet, then two questions."""
    stacked = []
    for item in score_line_chips(baseline):
        lever = CHIP_LEVER.get(item.message)
        if lever and lever not in card.levers and not card.best_achievable_only:
            stacked.append(ChatbotChip(label=STACK_LABELS[lever], message=item.message, from_chip=True))
    questions = [
        ChatbotChip(label="Which change should I start with?", message="Which change should I start with?", from_chip=False),
        ChatbotChip(label="How do I get there?", message="How do I get there?", from_chip=False),
    ]
    best = [] if card.best_achievable_only else [ChatbotChip(label="See the best I could reach", message="What's the best I could reach?", from_chip=True)]
    return (stacked[:2] + best + questions)[:5]


# ---------- AI prompt block ----------


def prompt_block(turn: ChatbotWhatIfTurn, card: ChatbotWhatIf | None) -> str:
    """The what-if facts for the single AI call. Only these numbers may be quoted."""
    lines: list[str] = []
    if card is not None:
        lines.append("WHAT-IF RESULT (from the patient's risk score; quote only these numbers):")
        if card.best_achievable_only:
            lines.append("- Question: the best the patient could reach on this score (every changeable factor below its cut-off).")
        else:
            lines.append("- Changes tried: " + "; ".join(f"{c.label}: {c.from_value} -> {c.to_value}" for c in card.changes))
        lines.append(
            f"- 10-year chance of a heart attack or stroke: now {card.baseline_label} ({card.baseline_band}), "
            f"with {'every changeable factor improved' if card.best_achievable_only else 'these changes'} "
            f"{card.scenario_label} ({card.scenario_band}); {card.change_text}. {card.natural_frequency} with these values."
        )
        doctor = ", ".join(DOCTOR_LABELS.get(item, item) for item in card.with_your_doctor)
        if card.best_achievable_only:
            if doctor:
                lines.append(f"- Reaching this includes targets worked on with their doctor: {doctor}.")
        else:
            lines.append(
                f"- Best achievable on this score: {card.best_label} ({card.best_band})"
                + (f"; that best estimate includes targets worked on with their doctor: {doctor}." if doctor else ".")
            )
        if card.changes:
            lines.append("- Where to start: " + ", ".join(f"{c.rank} {c.label}" for c in card.changes) + ".")
        if card.small_crossings:
            lines.append("- A small change crossed a score cut-off, so the jump overstates the real difference.")
        if card.warnings:
            lines.append("- Safety warnings (do not present this scenario as a goal if any is a danger): " + "; ".join(f"{w.severity}: {w.title}" for w in card.warnings) + ".")
        if card.high_band_caveat:
            lines.append("- In the high band this score tends to overestimate (about 34% predicted vs 24% observed on test data).")
        lines.append("- The card under your reply shows these numbers: reply in 2-3 short sentences and do not list every number.")
    else:
        lines.append(f"WHAT-IF STATUS: {turn.status}. Do not quote any risk number or percentage.")
        lines.append(
            {
                "unscored": "- The habits asked about are not measured by the 8-rule score: give brief guideline-based advice with citations, say the score does not include them, and mention the chips for changes that do affect the score.",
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
    if turn.chips:
        lines.append("- Chips shown under your reply: " + "; ".join(item.label for item in turn.chips) + ".")
    return "\n".join(lines)
