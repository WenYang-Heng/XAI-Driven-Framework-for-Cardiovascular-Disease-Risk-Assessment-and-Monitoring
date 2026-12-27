"""Guideline rules that take precedence over the model's 10-year CVD estimate on clinician pages.

The model can score a patient low even when a single finding already makes them high risk, or when a
first-event score does not apply at all. These rules are worked out from the saved inputs each time an
assessment is read, so they also cover older assessments. The stored model output is never changed.

Rules (Malaysian CPG on Primary and Secondary Prevention of CVD 2017, as summarised in Table 1 of
Wan Ahmad et al., Malays J Med Sci 2023;30(1):67-81):
- Established CVD (here: a previous stroke or earlier heart disease): high risk without a score.
- Very high blood pressure: high risk without a score. The review states "> 180/110"; "at or above" is used
  to match the action plan's safety rule.
- Diabetes: at least high risk without a score.

One more rule is about the data, not the guideline. Neither study had anyone under 30, so there is no percentage and no
band below that age, unless a rule above already makes the patient high risk. Assessments saved before 27 December 2026
(they have no "prevalent_chd") keep the percentage they were shown with.

VERIFY: check these criteria against the CPG itself, which has not been read directly.
"""

from typing import Any


VERY_HIGH_SYSTOLIC = 180
VERY_HIGH_DIASTOLIC = 110
MINIMUM_AGE = 30


def assess(features: dict[str, Any] | None, risk_level: str) -> dict[str, Any]:
    """The risk category to act on (None: not enough data), whether the score applies, and why (most urgent first)."""
    values = features or {}
    systolic, diastolic = values.get("sys_bp") or 0, values.get("dia_bp") or 0
    alerts: list[dict[str, str]] = []

    if systolic >= VERY_HIGH_SYSTOLIC or diastolic >= VERY_HIGH_DIASTOLIC:
        alerts.append({
            "code": "very_high_blood_pressure",
            "severity": "urgent",
            "title": f"Very high blood pressure: {systolic:g}/{diastolic:g} mmHg",
            "message": (
                "Readings at this level are high risk whatever the model estimates. Confirm the reading and "
                "assess the patient promptly, following your clinic's protocol."
            ),
        })
    heart_disease, stroke = values.get("prevalent_chd") == 1, values.get("prevalent_stroke") == 1
    established = heart_disease or stroke
    if established:
        history = "Previous stroke" if not heart_disease else "Earlier heart disease and stroke" if stroke else "Earlier heart disease"
        alerts.append({
            "code": "established_cvd",
            "severity": "warning",
            "title": f"{history}: high risk without a percentage",
            "message": (
                "This patient already has cardiovascular disease, so they are at high risk whatever the model estimates. "
                "Follow secondary prevention guidance."
            ),
        })
    if values.get("diabetes") == 1:
        alerts.append({
            "code": "diabetes",
            "severity": "warning",
            "title": "Diabetes: high risk by guideline",
            "message": "Malaysian guidance places patients with diabetes at high risk or above, whatever the model estimates.",
        })

    too_young = values.get("prevalent_chd") is not None and (values.get("age") or MINIMUM_AGE) < MINIMUM_AGE
    category = "high" if alerts else None if too_young else risk_level
    if too_young and not established:
        alerts.append({
            "code": "not_enough_data",
            "severity": "info",
            "title": f"Under {MINIMUM_AGE}: not enough data for a percentage",
            "message": (
                f"The study had nobody under {MINIMUM_AGE}, so a 10-year estimate would be a guess. Act on the readings themselves: "
                "smoking, blood pressure, cholesterol and blood sugar still matter at this age."
            ),
        })
    return {"score_applies": not (established or too_young), "risk_category": category, "alerts": alerts}
