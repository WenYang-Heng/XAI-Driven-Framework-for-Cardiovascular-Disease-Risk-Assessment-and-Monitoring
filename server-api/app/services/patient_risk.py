"""Patient check-ins scored by the clinicians' Tehran model.

The same answers give the same percentage and category on both sides: the inputs are the clinicians' (features.py), the
estimate comes from the same model in server-ml, and clinical_safety.py decides when there is no percentage and what is high
risk whatever the model says. This module only translates between the patient's form and those, in words for the patient.
"""

import os
from typing import Any

from app.features import TEHRAN_MODEL
from app.models import PatientAssessmentPrediction, PatientCheckInRequest
from app.services import chatbot_lookups, clinical_safety, ml_client
from app.services.lab_units import cholesterol_text, glucose_text
from app.services.score_card import DISCLAIMER, PREDICTION_METHOD as SCORE_CARD


OUTCOME = "10-year chance of a heart attack, other coronary heart disease, a stroke or dying from either"
MAXIMUM_AGE = 79  # above this the study has too few people of the same age (server-ml tehran_model.AGE_RANGE)
SMALL = 0.005  # under half a percentage point is too small to name as a reason, as on the clinician's page

# From here a reading is worth looking at even when most people of the same age have one like it.
RAISED = {"sys_bp": 140, "dia_bp": 90, "tot_chol": 200, "glucose": 100}
LABELS = {
    "smoking": "Smoking", "blood_pressure": "Blood pressure", "cholesterol": "Total cholesterol",
    "hdl": "HDL (\"good\") cholesterol", "glucose": "Blood sugar",
}


def model_in_use() -> str:
    """Which model scores patient check-ins. Off until the simulator, the chat and the action plan understand it too."""
    return TEHRAN_MODEL if os.getenv("PATIENT_RISK_MODEL") == TEHRAN_MODEL else SCORE_CARD


def features(request: PatientCheckInRequest) -> dict[str, Any]:
    """The answers under the names the clinician side and server-ml use."""
    yes = {"yes": 1, "no": 0}
    return {
        "sex": 1 if request.sex == "male" else 0,
        "age": request.age,
        "current_smoker": yes[request.smoking_status],
        "bp_meds": yes[request.bp_medication],
        "prevalent_stroke": yes[request.earlier_stroke],
        "prevalent_chd": yes[request.earlier_heart_disease],
        "diabetes": yes[request.diabetes_history],
        "tot_chol": request.total_cholesterol,
        "hdl": request.hdl_cholesterol,
        "sys_bp": request.systolic_bp,
        "dia_bp": request.diastolic_bp,
        "glucose": request.fasting_glucose,
    }


def to_save(request: PatientCheckInRequest) -> dict[str, Any]:
    """The answers as assessments_input stores them. The glucose range is worked out from the reading for the action plan."""
    glucose = request.fasting_glucose
    return {
        **request.model_dump(exclude={"risk_model"}),
        "bp_input_type": "exact",
        "cholesterol_input_type": "exact",
        "glucose_category": "well_above_normal" if glucose >= 126 else "above_normal" if glucose >= 100 else "normal",
        "weight_category": "unsure",
    }


async def predict(request: PatientCheckInRequest) -> PatientAssessmentPrediction:
    """Raises when server-ml can't answer. No other model steps in."""
    values = features(request)
    # Whether a percentage applies does not depend on the model's answer, so it is not asked when none does.
    if not clinical_safety.assess(values, "low")["score_applies"]:
        return _prediction(values, None)
    return _prediction(values, await ml_client.predict_context({**values, "model_name": TEHRAN_MODEL}))


def _prediction(values: dict[str, Any], result: dict[str, Any] | None) -> PatientAssessmentPrediction:
    safety = clinical_safety.assess(values, result["risk_level"] if result else "low")
    codes = [alert["code"] for alert in safety["alerts"]]
    if "established_cvd" in codes:
        codes = [code for code in codes if code != "diabetes"]  # one reason for the High category is enough
    if result is not None and values["age"] > MAXIMUM_AGE:
        codes.append("age_above_study")
    alerts = [{"code": code, **_alert(code, values, with_percentage=result is not None)} for code in codes]

    peers = (result or {}).get("peers")
    factors = _factors(peers["effects"], values) if peers else []
    raising = [factor for factor in factors if factor["applies"]]
    summary = [f"{factor['label']} is raising your estimate." for factor in raising] or [
        "No individual factor stands out in your estimate." if result else "There is no percentage for this check-in."
    ]
    return PatientAssessmentPrediction(
        risk_score=result["risk_score"] if result else None,
        risk_level=safety["risk_category"],
        confidence_level=None,
        prediction_method=TEHRAN_MODEL,
        estimated_inputs={},
        missing_inputs=[],
        explanation={
            "summary": [*summary, DISCLAIMER],
            # Same shape as the other methods, so history, the chat and action plans can read it.
            "xai": {
                "method": "PEER_COMPARISON",
                "top_factors": [
                    {
                        "feature": factor["key"],
                        "user_friendly_label": factor["label"],
                        "direction": "increased_risk",
                        "importance": factor["weight"],
                        "plain_language": f"{factor['label']} is raising your estimate.",
                        "modifiable": True,
                    }
                    for factor in raising
                ],
            },
            "risk_model": {
                "model_name": TEHRAN_MODEL,
                "model_version": result["model_version"] if result else None,
                "outcome": OUTCOME,
                "score_applies": safety["score_applies"],
                "typical_risk": peers["typical_risk"] if peers else None,
                "factors": factors,
                "alerts": alerts,
            },
            "disclaimer": DISCLAIMER,
        },
    )


def _factors(effects: list[dict[str, Any]], values: dict[str, Any]) -> list[dict[str, Any]]:
    """What moves the estimate away from a typical person of the same age and sex, biggest rise first."""
    readings = {
        "smoking": "You smoke" if values["current_smoker"] else "You don't smoke",
        "blood_pressure": f"{values['sys_bp']:g}/{values['dia_bp']:g} mmHg" + (", with medicine" if values["bp_meds"] else ""),
        "cholesterol": cholesterol_text(values["tot_chol"]),
        "hdl": cholesterol_text(values["hdl"]),
        "glucose": glucose_text(values["glucose"]) + (", with diabetes" if values["diabetes"] else ""),
    }
    return [
        {
            "key": effect["factor"],
            "label": LABELS[effect["factor"]],
            "reading": readings[effect["factor"]],
            "applies": effect["value"] >= SMALL,
            "weight": effect["value"],
            "note": None if effect["value"] >= SMALL else _still_raised(effect["factor"], values),
        }
        for effect in sorted(effects, key=lambda item: item["value"], reverse=True)
    ]


def _still_raised(factor: str, values: dict[str, Any]) -> str | None:
    """Many people of the same age have raised readings too, so one can fail to stand out. That does not make it healthy."""
    common = "Many people of your age have a reading like this, so it doesn't stand out in the estimate, but it is still"
    if factor == "blood_pressure" and (values["sys_bp"] >= RAISED["sys_bp"] or values["dia_bp"] >= RAISED["dia_bp"]):
        return f"{common} at or above {RAISED['sys_bp']}/{RAISED['dia_bp']} mmHg."
    if factor == "cholesterol" and values["tot_chol"] >= RAISED["tot_chol"]:
        return f"{common} at or above {cholesterol_text(RAISED['tot_chol'])}."
    if factor == "glucose" and values["glucose"] >= RAISED["glucose"]:
        return f"{common} at or above {glucose_text(RAISED['glucose'])}."
    return None


def _alert(code: str, values: dict[str, Any], with_percentage: bool) -> dict[str, str]:
    """clinical_safety.py's rules in words for the patient. They are this app's rules, not a statement of what a guideline says."""
    if code == "very_high_blood_pressure":
        reading = chatbot_lookups.stated_reading_text(values["sys_bp"], values["dia_bp"], False)
        return {"severity": "urgent", "title": "Your blood pressure is very high", "message": reading or ""}
    if code == "established_cvd":
        return {
            "severity": "warning",
            "title": "Why there is no percentage",
            "message": (
                "You reported a previous heart condition or stroke. CardioXAI does not provide a first-event risk percentage in this "
                "situation. Your care and follow-up are especially important. Please discuss your individual risk with your healthcare professional."
            ),
        }
    if code == "diabetes":
        differs = "Your estimated percentage and risk category may therefore differ. " if with_percentage else ""
        return {
            "severity": "warning",
            "title": "Why your risk category is High",
            "message": f"Because you reported diabetes, CardioXAI uses a more cautious risk category. {differs}Discuss your individual risk with your healthcare professional.",
        }
    if code == "not_enough_data":
        return {
            "severity": "info",
            "title": "Why an estimate is unavailable",
            "message": (
                f"The study used to develop this model included people aged {clinical_safety.MINIMUM_AGE} and above. There is insufficient evidence "
                "to provide a reliable percentage for your age. Smoking, blood pressure, cholesterol and blood sugar still matter at your age."
            ),
        }
    return {
        "severity": "info",
        "title": "Your estimate is less certain",
        "message": f"The study behind it had few people over {MAXIMUM_AGE}. Please discuss what it means for you with your healthcare professional.",
    }
