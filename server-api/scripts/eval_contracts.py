"""Deterministic checks for the synthetic plan evaluation. No AI or storage access."""

import re
from collections.abc import Iterator
from dataclasses import dataclass

from scripts.eval_rules import item_texts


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
_UNIT = re.compile(
    r"\s*-?\s*(?:(?:lower-salt|fibre-rich|extra|sweet|home bp|short|easy|brisk)\s+)?"
    r"(kg/m[²2]|mg/dl|mmhg|kg|cm|minutes?|mins?|hours?|days?|weeks?|months?|"
    r"meals?|servings?|readings?|drinks?|questions?|floors?|walks?|times?|sessions?)\b|\s*(%)"
)
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
          "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30}
_WORD_NUMBER = re.compile(r"\b(" + "|".join(_WORDS) + r")\b")
_METRICS = {"bp", "mmhg", "bmi", "kg", "mg/dl", "cm", "%"}
_LABELS = {"blood pressure": "bp", "bp": "bp", "cholesterol": "mg/dl", "height": "cm",
           "weight": "kg", "bmi": "bmi", "risk": "%"}
_LABEL = re.compile(r"\b(" + "|".join(_LABELS) + r")(?: is| of| about| was|:| reported as)*\s*$")


def patient_metrics(inputs: dict, risk_score: float | None) -> frozenset[Quantity]:
    values = set()
    for field, unit in (("weight", "kg"), ("height_cm", "cm"), ("total_cholesterol", "mg/dl")):
        if inputs.get(field) is not None:
            values.add(Quantity(unit, f"{inputs[field]:g}"))
    if inputs.get("systolic_bp") and inputs.get("diastolic_bp"):
        values.add(Quantity("bp", f"{inputs['systolic_bp']:g}/{inputs['diastolic_bp']:g}"))
    if inputs.get("weight") and inputs.get("height_cm"):
        bmi = inputs["weight"] / (inputs["height_cm"] / 100) ** 2
        values.update(Quantity("bmi", value) for value in (f"{bmi:.1f}", f"{bmi:.0f}"))
    if risk_score is not None:
        values.add(Quantity("%", f"{risk_score * 100:g}"))
    return frozenset(values)


def claims(text: str) -> Iterator[tuple[Quantity, str]]:
    """Yield a typed quantity and its use. An unrecognised digit still produces a failure."""
    text = text.lower().replace("–", "-")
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
        if unit in {"meal", "walk"} and found and re.match(r"\s*(this|per|each|a) week\b", tail[found.end():]):
            unit = "session"
        if unit == "session" and found and re.match(r"\s*(daily|per day|a day|each day)\b", tail[found.end():]):
            unit = "daily_session"
        label = _LABEL.search(before)
        if label and _LABELS[label[1]] != unit:
            yield Quantity("wrong_unit", value), "patient"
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


def number_errors(text: str, allowed: Allowlist) -> list[str]:
    errors = []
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


def goal_signature(item: dict) -> tuple:
    """Ignore new database IDs and progress. Preserve ordering, including repeated factors."""
    return (item["factor_key"], item["pillar"], item.get("goal"), item.get("also_covers", []),
            item.get("locked", False), item_texts(item) if item.get("locked") else None)


def regeneration_metrics(before: list[dict], after: list[dict]) -> dict[str, int]:
    from app.services.action_plan_usefulness import ai_writable

    # Until the writer reports fallback reasons, retained steps are an observable proxy.
    eligible = retained = 0
    unchanged = len(before) == len(after)
    for i, item in enumerate(before):
        same = i < len(after) and goal_signature(item) == goal_signature(after[i])
        unchanged &= same
        timed = item["factor_key"] == "high_risk" or item.get("timeframe", "").lower().startswith("within ")
        if ai_writable(item) and not timed:
            eligible += 1
            retained += int(same and item["next_step"] == after[i]["next_step"])
    return {"goal_violations": int(not unchanged), "eligible_steps": eligible, "retained_steps": retained}


def grounding_errors(plan: dict, assessment: dict, inputs: dict, original: list[dict] | None = None) -> list[str]:
    from app.services.action_plan_constraints import PlanConstraints
    from app.services.action_plan_fallback_service import fallback_item_for

    limits = PlanConstraints.model_validate(plan["constraints"])
    risk = assessment["risk_score"]
    errors = []
    header = Allowlist(patient_metrics(inputs, risk), frozenset(), frozenset())
    for field in ("title", "summary"):
        errors.extend(number_errors(plan.get(field, ""), header))
    for index, item in enumerate(plan["items"]):
        if item.get("locked"):
            continue  # clinician wording is checked for exact preservation
        template = fallback_item_for(item["factor_key"], item["pillar"], assessment, inputs, plan["preferences"], limits)
        goal = original[index]["goal"] if original and index < len(original) else template
        allowed = allowlist(inputs, risk, template, goal)
        for text in item_texts(item):
            errors.extend(f"{index}:{error}" for error in number_errors(text, allowed))
    return errors
