"""Typed numerical evidence for action plan generation and offline evaluation."""

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass

from app.services.action_plan_constraints import PlanConstraints
from app.services.action_plan_quality import TEXT_FIELDS
from app.services.lab_units import cholesterol_mmol


def v2_enabled() -> bool:
    """On unless switched off, whichever generator is used."""
    return (os.getenv("ACTION_PLAN_V2_ENABLED") or "true").strip().lower() in {"true", "1", "yes", "on"}


def item_texts(item: dict) -> Iterator[str]:
    for field in (*TEXT_FIELDS, "factor"):
        if item.get(field):
            yield item[field]
    yield from item.get("specific_examples") or []
    if item.get("goal"):
        yield item["goal"]["target"]


@dataclass(frozen=True)
class Quantity:
    unit: str
    value: str


@dataclass(frozen=True)
class Allowlist:
    patient_metrics: frozenset[Quantity]
    locked_goal_targets: frozenset[Quantity]
    guideline_values: frozenset[Quantity]


# Preserve a BP pair as one value. Do not read the 2 in kg/m2 as a separate claim.
_NUMBER = re.compile(r"(?<!\w)\d+(?:\.\d+)?(?:\s*/\s*\d+)?")
_WEEKLY = re.compile(r"\s*(?:(?:this|per|each|every|a) week|weekly|/\s*week)\b")
_UNIT = re.compile(
    r"\s*-?\s*(?:(?:lower-salt|fibre-rich|extra|sweet|home bp|home blood pressure|home|blood pressure|bp|short|easy|brisk|level)\s+)?"
    r"(kg/m[²2]|mmol/l|mg/dl|mmhg|kg|cm|minutes?|mins?|hours?|days?|weeks?|months?|"
    r"meals?|servings?|teaspoons?|readings?|drinks?|questions?|floors?|walks?|times?|sessions?)\b|\s*(%)"
)
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
          "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
          "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
          "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60}
_WORD_NUMBER = re.compile(r"\b(" + "|".join(_WORDS) + r")\b")
_METRICS = {"bp", "mmhg", "bmi", "kg", "mmol/l", "mg/dl", "cm", "%"}
_LABELS = {"blood pressure": "bp", "bp": "bp", "cholesterol": "mmol/l", "height": "cm",
           "weight": "kg", "bmi": "bmi", "risk": "%"}
_LABEL = re.compile(r"\b(" + "|".join(_LABELS) + r")(?: is| of| about| was|:| reported as)*\s*$")


def patient_metrics(inputs: dict, risk_score: float | None) -> frozenset[Quantity]:
    values = set()
    for field, unit in (("weight", "kg"), ("height_cm", "cm")):
        if inputs.get(field) is not None:
            values.add(Quantity(unit, f"{inputs[field]:g}"))
    if inputs.get("total_cholesterol") is not None:
        mmol = cholesterol_mmol(inputs["total_cholesterol"])
        values.update(Quantity("mmol/l", value) for value in (f"{mmol:.1f}", f"{mmol:g}"))
    if inputs.get("systolic_bp") and inputs.get("diastolic_bp"):
        values.add(Quantity("bp", f"{inputs['systolic_bp']:g}/{inputs['diastolic_bp']:g}"))
    elif inputs.get("systolic_bp"):
        values.add(Quantity("systolic", f"{inputs['systolic_bp']:g}"))
    if inputs.get("weight") and inputs.get("height_cm"):
        bmi = float(inputs["weight"]) / (float(inputs["height_cm"]) / 100) ** 2
        values.update(Quantity("bmi", value) for value in (f"{bmi:.1f}", f"{bmi:.0f}"))
    if risk_score is not None:
        values.add(Quantity("%", f"{risk_score * 100:g}"))
    return frozenset(values)


def claims(text: str) -> Iterator[tuple[Quantity, str]]:
    """Yield a typed quantity and its use. An unrecognised digit still produces a failure."""
    text = text.lower().replace("–", "-")
    text = re.sub(r"\b(once|twice)(?=\s+(?:a|per|each|every) (?:week|day)\b)",
                  lambda m: "1 time" if m[0] == "once" else "2 times", text)
    text = _WORD_NUMBER.sub(lambda m: str(_WORDS[m[0]]) if _UNIT.match(text, m.end()) else m[0], text)
    for match in _NUMBER.finditer(text):
        value = re.sub(r"\s+", "", match[0])
        before, after = text[:match.start()], text[match.end():]
        # Both ends of a range carry the unit, e.g. 7 to 9 hours or 2-3 questions.
        tail = re.sub(r"^\s*(?:to|-)\s*\d+\s*", " ", after)
        found = _UNIT.match(tail)
        unit = (found[1] or found[2]).rstrip("s") if found else ""
        if "/" in value and unit in ("", "mmhg"):
            unit = "bp"
        elif unit in ("kg/m2", "kg/m²") or (not unit and re.search(r"\bbmi(?: is| of| about| was|:)*\s*$", before)):
            unit = "bmi"
        elif unit == "min":
            unit = "minute"
        elif unit == "time":
            unit = "session"
        elif not unit and after.startswith(" or more than ") and "hours" in after:
            unit = "hour"
        suffix = tail[found.end():] if found else ""
        if unit in {"meal", "walk", "day"} and _WEEKLY.match(suffix):
            unit = "session"
        if unit == "minute" and re.match(r"\s*(?:of (?:moderate-intensity )?activity\s+)?(?:a week|per week|weekly|/\s*week)\b", suffix):
            unit = "weekly_minutes"
        if unit == "session" and re.match(r"\s*(daily|per day|a day|each day|every day)\b", suffix):
            unit = "daily_session"
        label = _LABEL.search(before)
        if label and _LABELS[label[1]] != unit:
            yield Quantity("wrong_unit", value), "patient"
            continue
        if unit == "mmhg" and re.match(r"\s*mmhg systolic\b", after) and not before.endswith("roughly "):
            yield Quantity("systolic", value), "patient"
            continue
        if unit in _METRICS:
            # Attribute a threshold only when explicitly labelled. Patient language takes precedence.
            patient = re.search(r"\b(your|reported|reading|recorded)\b[^.,;]{0,28}$", before)
            guideline = re.search(r"\b(guideline|cpg|threshold|cut-off|roughly)\b[^.,;]{0,60}$", before)
            guideline = guideline or re.match(r"\s*(?:mmhg\s*)?(?:threshold|level the malaysian cpg|cut-off|lost)\b", after)
            kind = "guideline" if guideline and not patient else "patient"
        else:
            kind = "action"
        yield Quantity(unit, value), kind


def allowlist(inputs: dict, risk_score: float | None, template: dict, goal: dict) -> Allowlist:
    # Only the independent rule template supplies routine quantities. Generated prose never authorises itself.
    targets = {q for q, kind in claims(goal["target"]) if kind == "action" and q.unit}
    targets.add(Quantity("session", str(goal["sessions_per_week"])))
    locked_units = {q.unit for q in targets}
    rules = {q for text in item_texts(template) for q, kind in claims(text)
             if q.unit and kind != "patient" and q.unit not in locked_units}
    # Existing classification threshold in action_plan_factors._blood_pressure_detail.
    if template.get("factor_key") == "blood_pressure":
        rules.add(Quantity("bp", "140/90"))
    return Allowlist(patient_metrics(inputs, risk_score), frozenset(targets), frozenset(rules))


# "One reading alone does not confirm hypertension": the guideline's own caution about a single measurement, not an
# amount to do. Only the negated statement is skipped; "one reading confirms ..." and "take one reading" are not.
_SINGLE_READING_CAUTION = re.compile(
    r"\b(?:one|a single|1) (?:(?:home|bp|blood pressure|high) )*reading(?: alone| on its own| by itself)?,? "
    r"(?:does not|doesn['’]t|cannot|can['’]t|is not enough to|isn['’]t enough to) (?:by itself )?(?:confirm|diagnose|establish|prove)\b"
    r"|\bwithout treating one reading(?: alone)? as (?:a diagnosis|a condition)\b", re.IGNORECASE)


def number_errors(text: str, allowed: Allowlist) -> list[str]:
    errors = []
    text = _SINGLE_READING_CAUTION.sub(" ", text)
    for quantity, kind in claims(text):
        if kind == "patient":
            valid = quantity in allowed.patient_metrics
        elif kind == "guideline":
            valid = quantity in allowed.guideline_values
        else:
            valid = quantity in allowed.locked_goal_targets or quantity in allowed.guideline_values
        if not valid:
            errors.append(f"{kind}:{quantity.unit or 'unknown'}")
    return errors


def item_errors(item: dict, allowed: Allowlist) -> list[str]:
    errors = [error for text in item_texts(item) for error in number_errors(text, allowed)]
    sessions = (item.get("goal") or item).get("sessions_per_week")
    if Quantity("session", str(sessions)) not in allowed.locked_goal_targets:
        errors.append("goal:sessions")
    return errors


def header_errors(plan: dict, inputs: dict, risk: float | None) -> list[str]:
    header = Allowlist(patient_metrics(inputs, risk), frozenset(), frozenset())
    return [error for field in ("title", "summary", "disclaimer")
            for error in number_errors(plan.get(field, ""), header)]


def _errors_by_item(plan: dict, assessment: dict, inputs: dict, preferences: dict | None,
                    limits: PlanConstraints, original: list[dict] | None = None) -> dict[int, list[str]]:
    from app.services.action_plan_fallback_service import fallback_item_for

    risk = assessment.get("risk_score")
    found = {}
    for index, item in enumerate(plan["items"]):
        if item.get("locked"):
            continue  # clinician wording is checked for exact preservation
        template = fallback_item_for(item["factor_key"], item["pillar"], assessment, inputs, preferences, limits)
        goal = original[index]["goal"] if original and index < len(original) else template
        errors = item_errors(item, allowlist(inputs, risk, template, goal))
        if errors:
            found[index] = errors
    return found


def failing_items(plan: dict, assessment: dict, inputs: dict, preferences: dict | None,
                  limits: PlanConstraints) -> list[int]:
    """Positions of the unlocked items whose numbers the rule templates and patient values do not support."""
    return sorted(_errors_by_item(plan, assessment, inputs, preferences, limits))


def grounding_errors(plan: dict, assessment: dict, inputs: dict, preferences: dict | None,
                     limits: PlanConstraints, original: list[dict] | None = None) -> list[str]:
    errors = header_errors(plan, inputs, assessment.get("risk_score"))
    for index, item_errors_found in _errors_by_item(plan, assessment, inputs, preferences, limits, original).items():
        errors.extend(f"{index}:{error}" for error in item_errors_found)
    return errors
