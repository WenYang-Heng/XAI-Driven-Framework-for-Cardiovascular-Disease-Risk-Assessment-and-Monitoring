"""Patient assessments scored by the Framingham FasterRisk score card (server-ml /framingham/predict).

This module only translates: intake answers -> the card's inputs, and the card's line-by-line result ->
patient-facing factors. Patients never see points; each factor gets an effect word, and changeable ones
get an exact "what if" estimate from the card.
"""

from typing import Any

from app.models import PatientAssessmentPrediction, PatientAssessmentRequest


PREDICTION_METHOD = "fasterrisk_score_card"
OUTCOME = "10-year chance of coronary heart disease"
DISCLAIMER = "This result is an estimate and is not a medical diagnosis."

# Stand-in glucose values: the card only asks "glucose >= 126 mg/dL?".
GLUCOSE_DIABETES_RANGE = 126.0
GLUCOSE_BELOW_DIABETES_RANGE = 100.0

# Card weight of a factor -> the word patients see. The card's weights are 2, 3, 5 (age can add up to 6).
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

    payload = {
        "male": 1 if request.sex == "male" else 0,
        "age": float(request.age),
        "currentSmoker": 1 if smoker else 0,
        "cigsPerDay": cigs_per_day,
        "prevalentHyp": 1 if request.diagnosed_hypertension == "yes" else 0,
        "diabetes": 1 if request.diabetes_history == "yes" else 0,
        "glucose": GLUCOSE_DIABETES_RANGE if in_diabetes_range else GLUCOSE_BELOW_DIABETES_RANGE,
    }
    return payload, missing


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
    """Group card lines into patient factors (both age lines -> one 'Your age' factor)."""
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
        if applied:
            return {
                "label": "Diagnosed high blood pressure",
                "note": "This score counts the diagnosis itself. Keeping your blood pressure under control still protects your heart.",
            }
        if "hypertension_diagnosis" in missing:
            return {"label": "High blood pressure diagnosis", "note": "You weren't sure, so this wasn't counted."}
        return {"label": "High blood pressure diagnosis"}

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

    # A line from a retrained card this module doesn't know yet: show the card's own label.
    return {"label": lines[0]["label"]}
