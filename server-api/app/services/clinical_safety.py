"""Guideline rules that take precedence over the model's 10-year CVD estimate on clinician pages.

The model can score a patient low even when a single finding already makes them high risk, or when a
first-event score does not apply at all. These rules are worked out from the saved inputs each time an
assessment is read, so they also cover older assessments. The stored model output is never changed.

Rules (Malaysian CPG on Primary and Secondary Prevention of CVD 2017, as summarised in Table 1 of
Wan Ahmad et al., Malays J Med Sci 2023;30(1):67-81):
- Established CVD (here: a previous stroke): the score does not apply.
- Very high blood pressure: high risk without a score. The review states "> 180/110"; "at or above" is used
  to match the action plan's safety rule.
- Diabetes: at least high risk without a score.

VERIFY: check these criteria against the CPG itself, which has not been read directly.
"""

from typing import Any


VERY_HIGH_SYSTOLIC = 180
VERY_HIGH_DIASTOLIC = 110


def assess(features: dict[str, Any] | None, risk_level: str) -> dict[str, Any]:
    """The risk category to act on, whether the score applies, and why (most urgent first)."""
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
    score_applies = values.get("prevalent_stroke") != 1
    if not score_applies:
        alerts.append({
            "code": "established_cvd",
            "severity": "warning",
            "title": "Previous stroke: this score does not apply",
            "message": (
                "The model estimates the risk of a first event, and this patient already has cardiovascular disease. "
                "Treat as high risk and follow secondary prevention guidance."
            ),
        })
    if values.get("diabetes") == 1:
        alerts.append({
            "code": "diabetes",
            "severity": "warning",
            "title": "Diabetes: high risk by guideline",
            "message": "Malaysian guidance places patients with diabetes at high risk or above, whatever the model estimates.",
        })

    return {"score_applies": score_applies, "risk_category": "high" if alerts else risk_level, "alerts": alerts}
