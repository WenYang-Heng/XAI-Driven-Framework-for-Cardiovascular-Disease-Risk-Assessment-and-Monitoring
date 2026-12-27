"""Patient assessments scored by the Framingham FasterRisk score card (server-ml /framingham/predict).

This module only translates: intake answers -> the card's inputs, and the card's line-by-line result ->
patient-facing factors. Patients never see points; each factor gets an effect word, and changeable ones
get an exact "what if" estimate from the card.
"""

import json
from typing import Any

from app.models import PatientAssessmentPrediction, PatientAssessmentRequest
from app.services.lab_units import in_mmol
from app.services.patient_targets import CHOLESTEROL_CUT_OFF


# Same value for every score card. Which card scored an assessment is in
# explanation["score_card"]["card_version"]; score-card assessments without it came from the old
# 6-rule card (10-year CHD outcome) and are tagged LEGACY_CARD_VERSION in history.
PREDICTION_METHOD = "fasterrisk_score_card"
CARD_VERSION = "cvd10-8rule-2026-12-13"
CARD_RULES = 8
LEGACY_CARD_VERSION = "chd10-6rule"
OUTCOME = "10-year chance of a heart attack or stroke"
DISCLAIMER = "This result is an estimate and is not a medical diagnosis."

# The card only asks yes/no questions ("value >= cut-off"), so a category is sent as a stand-in
# value on the right side of each cut-off. Intake ranges (assessment form):
#   cholesterol: normal < 200, above normal 200-239, well above normal >= 240 mg/dL (card: >= 200)
#   blood sugar: normal < 100, above normal 100-125, well above normal >= 126 mg/dL (card: >= 126)
GLUCOSE_DIABETES_RANGE = 126.0
GLUCOSE_BELOW_DIABETES_RANGE = 100.0
CHOLESTEROL_CATEGORY_VALUES = {"normal": 180.0, "above_normal": 220.0, "well_above_normal": 260.0}
CHOLESTEROL_UNKNOWN = 180.0  # counted as below 200 and reported missing
# Stand-in diastolic value, below the card's 100 cut-off. Used when BP is unknown (reported missing)
# and for a BP category: categories have no diastolic value and no defined diastolic range (the
# current intake form only asks for exact numbers), so a category never counts as >= 100 and is not
# reported missing.
DIASTOLIC_BELOW_CUT_OFF = 80.0
# Only for clients that send a weight category instead of height + weight.
BMI_CATEGORY_VALUES = {"healthy": 22.0, "overweight": 27.0, "obese": 32.0}
BMI_UNKNOWN = 22.0  # counted as below 25 and reported missing

# Card weight of a factor -> the word patients see. The 8-rule card's lines are worth 2-5; the blood
# pressure factor can add up to 6 (diagnosis 3 + diastolic 100+ 3).
BIGGEST_FROM = 5
MEDIUM_FROM = 3


def card_inputs(request: PatientAssessmentRequest) -> tuple[dict[str, Any], list[str]]:
    """Intake answers -> /framingham/predict payload, plus the answers we had to treat as 'no'."""
    missing: list[str] = []
    smoker = request.smoking_status == "yes"

    if not smoker:
        cigs_per_day = 0.0
    elif request.cigarettes_per_day == "10_or_more":
        cigs_per_day = 10.0
    else:
        cigs_per_day = 5.0
        if request.cigarettes_per_day is None:
            missing.append("cigarettes_per_day")

    if request.diagnosed_hypertension not in {"yes", "no"}:
        missing.append("hypertension_diagnosis")

    in_diabetes_range = request.diabetes_history == "yes" or request.glucose_category == "well_above_normal"
    if not in_diabetes_range and request.glucose_category == "unknown" and request.diabetes_history == "unsure":
        missing.append("glucose")

    if request.cholesterol_input_type == "exact" and request.total_cholesterol is not None:
        total_cholesterol = float(request.total_cholesterol)
    elif request.cholesterol_input_type == "category" and request.cholesterol_category:
        total_cholesterol = CHOLESTEROL_CATEGORY_VALUES[request.cholesterol_category]
    else:
        total_cholesterol = CHOLESTEROL_UNKNOWN
        missing.append("cholesterol")

    if request.bp_input_type == "exact" and request.diastolic_bp is not None:
        diastolic_bp = float(request.diastolic_bp)
    else:
        diastolic_bp = DIASTOLIC_BELOW_CUT_OFF
        if request.bp_input_type != "category":
            missing.append("diastolic_bp")

    bmi = body_mass_index(request)
    if bmi is None:
        bmi = BMI_UNKNOWN
        missing.append("bmi")

    payload = {
        "male": 1 if request.sex == "male" else 0,
        "age": float(request.age),
        "currentSmoker": 1 if smoker else 0,
        "cigsPerDay": cigs_per_day,
        "prevalentHyp": 1 if request.diagnosed_hypertension == "yes" else 0,
        "diabetes": 1 if request.diabetes_history == "yes" else 0,
        "glucose": GLUCOSE_DIABETES_RANGE if in_diabetes_range else GLUCOSE_BELOW_DIABETES_RANGE,
        "totChol": total_cholesterol,
        "diaBP": diastolic_bp,
        "BMI": bmi,
    }
    return payload, missing


def body_mass_index(request: PatientAssessmentRequest) -> float | None:
    """BMI from height and weight, else a stand-in from the weight category, else None."""
    if request.height_cm and request.weight:
        return round(request.weight / (request.height_cm / 100) ** 2, 1)
    return BMI_CATEGORY_VALUES.get(request.weight_category)


def card_version_of(assessment: dict[str, Any]) -> str | None:
    """Which card scored a stored assessment: CARD_VERSION, LEGACY_CARD_VERSION or None (not a score card)."""
    if assessment.get("prediction_method") != PREDICTION_METHOD:
        return None
    explanation = assessment.get("explanation")
    if isinstance(explanation, str):
        try:
            explanation = json.loads(explanation)
        except ValueError:
            explanation = None
    card = explanation.get("score_card") if isinstance(explanation, dict) else None
    version = card.get("card_version") if isinstance(card, dict) else None
    return version or LEGACY_CARD_VERSION


def tag_card_version(assessment: dict[str, Any]) -> dict[str, Any]:
    """History item with `score_card_version`, so results from different cards are never compared. Results saved while
    the app used mg/dL are shown in mmol/L."""
    return {**assessment, "explanation": in_mmol(assessment.get("explanation")), "score_card_version": card_version_of(assessment)}


def build_prediction(request: PatientAssessmentRequest, card_result: dict[str, Any], missing: list[str]) -> PatientAssessmentPrediction:
    factors = patient_factors(request, card_result.get("breakdown", []), missing)
    raising = sorted((f for f in factors if f["applies"]), key=lambda f: f["weight"], reverse=True)

    summary = [f"{factor['label']} is raising your estimate." for factor in raising]
    if not summary:
        summary = ["None of the factors this score uses are raising your estimate."]
    summary.append(DISCLAIMER)

    explanation = {
        "summary": summary,
        # Same shape as the ML explanations so history, the chatbot and action plans keep working.
        "xai": {
            "method": "SCORE_CARD",
            "top_factors": [
                {
                    "feature": factor["key"],
                    "user_friendly_label": factor["label"],
                    "direction": "increased_risk",
                    "importance": factor["weight"],
                    "plain_language": f"{factor['label']} is raising your estimate.",
                    "modifiable": factor["changeable"],
                }
                for factor in raising
            ],
        },
        "score_card": {
            "card_version": CARD_VERSION,
            "rules": CARD_RULES,
            "outcome": OUTCOME,
            "factors": factors,
            "total_points": card_result.get("total_points"),
        },
        "disclaimer": DISCLAIMER,
    }

    return PatientAssessmentPrediction(
        risk_score=card_result["risk"],
        risk_level=card_result["risk_level"],
        confidence_level="high" if not missing else "medium" if len(missing) == 1 else "low",
        prediction_method=PREDICTION_METHOD,
        estimated_inputs={},
        missing_inputs=missing,
        explanation=explanation,
    )


def patient_factors(
    request: PatientAssessmentRequest, breakdown: list[dict[str, Any]], missing: list[str]
) -> list[dict[str, Any]]:
    """Group card lines into patient factors (diagnosis + diastolic 100+ -> one 'blood_pressure' factor)."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for line in breakdown:
        groups.setdefault(_factor_key(line["field"]), []).append(line)

    factors = []
    for key, lines in groups.items():
        applied = [line for line in lines if line.get("applies")]
        weight = sum(line["points"] for line in applied)
        factor = {
            "key": key,
            "applies": bool(applied),
            "weight": weight,
            "effect": effect_word(weight) if applied else None,
            "changeable": False,
            "risk_if_changed": None,
            "change_hint": None,
            "note": None,
            **_describe(key, request, lines, applied, missing),
        }
        factors.append(factor)
    return factors


def effect_word(weight: int) -> str:
    if weight >= BIGGEST_FROM:
        return "biggest"
    if weight >= MEDIUM_FROM:
        return "medium"
    return "smaller"


def _factor_key(field: str) -> str:
    return {
        "age": "age",
        "male": "sex",
        "cigsPerDay": "smoking",
        "currentSmoker": "smoking",
        "prevalentHyp": "blood_pressure",
        "glucose": "glucose",
        "diabetes": "glucose",
        "totChol": "cholesterol",
        "diaBP": "blood_pressure",
        "BMI": "weight",
    }.get(field, field)


def _describe(
    key: str,
    request: PatientAssessmentRequest,
    lines: list[dict[str, Any]],
    applied: list[dict[str, Any]],
    missing: list[str],
) -> dict[str, Any]:
    if key == "age":
        top = max((line["threshold"] for line in applied), default=None)
        label = f"Your age ({top:g} or older)" if top is not None else "Your age"
        return {"label": label}

    if key == "sex":
        return {"label": "Being male" if applied else "Being female"}

    if key == "smoking":
        if applied:
            return {
                "label": "Smoking 10 or more cigarettes a day",
                "changeable": True,
                "risk_if_changed": applied[0].get("risk_if_not_applied") if len(applied) == 1 else None,
                "change_hint": "If you stopped smoking",
            }
        if request.smoking_status == "yes":
            note = (
                "We didn't know how much you smoke, so this wasn't counted."
                if "cigarettes_per_day" in missing
                else "This score only counts 10 or more a day, but any smoking harms your heart."
            )
            return {"label": "Smoking", "note": note}
        return {"label": "Smoking"}

    if key == "blood_pressure":
        diagnosis = next((line for line in applied if line["field"] == "prevalentHyp"), None)
        reading = next((line for line in applied if line["field"] == "diaBP"), None)
        diagnosis_note = "This score counts the diagnosis itself. Keeping your blood pressure under control still protects your heart."
        if reading:
            return {
                "label": "Diagnosed high blood pressure and a lower number of 100 mmHg or higher"
                if diagnosis
                else "Lower blood pressure number 100 mmHg or higher",
                "changeable": True,
                "risk_if_changed": reading.get("risk_if_not_applied"),
                "change_hint": "If your lower blood pressure number came down below 100 mmHg, with your doctor",
                "note": diagnosis_note if diagnosis else None,
            }
        if diagnosis:
            return {"label": "Diagnosed high blood pressure", "note": diagnosis_note}
        unknown = [part for part, key_ in (("whether you have a diagnosis", "hypertension_diagnosis"), ("your lower blood pressure number", "diastolic_bp")) if key_ in missing]
        if unknown:
            return {"label": "Blood pressure", "note": f"We didn't know {' or '.join(unknown)}, so this wasn't counted."}
        return {"label": "Blood pressure"}

    if key == "glucose":
        if applied:
            if request.diabetes_history == "yes":
                return {
                    "label": "Diabetes",
                    "note": "This score counts diabetes itself. Keeping your blood sugar in your target range still protects your heart.",
                }
            return {
                "label": "Blood sugar in the diabetes range",
                "changeable": True,
                "risk_if_changed": applied[0].get("risk_if_not_applied") if len(applied) == 1 else None,
                "change_hint": "If your blood sugar came down below the diabetes range",
            }
        if "glucose" in missing:
            return {"label": "Blood sugar", "note": "Your blood sugar level wasn't known, so this wasn't counted."}
        return {"label": "Blood sugar"}

    if key == "cholesterol":
        if applied:
            return {
                "label": f"Total cholesterol {CHOLESTEROL_CUT_OFF} or higher",
                "changeable": True,
                "risk_if_changed": applied[0].get("risk_if_not_applied"),
                "change_hint": f"If your total cholesterol came down below {CHOLESTEROL_CUT_OFF}",
            }
        if "cholesterol" in missing:
            return {"label": "Cholesterol", "note": "Your cholesterol level wasn't known, so this wasn't counted."}
        return {"label": "Cholesterol"}

    if key == "weight":
        if applied:
            return {
                "label": "Body weight (BMI 25 or higher)",
                "changeable": True,
                "risk_if_changed": applied[0].get("risk_if_not_applied"),
                "change_hint": "If your BMI came down below 25",
            }
        if "bmi" in missing:
            return {"label": "Body weight", "note": "Your height and weight weren't known, so this wasn't counted."}
        return {"label": "Body weight"}

    # A line from a retrained card this module doesn't know yet: show the card's own label.
    return {"label": in_mmol(lines[0]["label"])}
