"""Clinical goals and score-card cut-offs for patient what-ifs (server copy of the frontend's
`frontend/src/pages/patient/action-plan/targets.ts`; keep the two in step, a test checks both).

The goal is what the patient aims for; the cut-off is where a line of the 8-rule score switches off.
"""

from dataclasses import dataclass

# 8-rule patient card cut-offs (server-ml/app/score_cards/framingham.json; checked by a test).
CARD_CUT_OFFS = {"diastolic": 100.0, "bmi": 25.0, "cholesterol": 200.0, "glucose": 126.0, "cigarettes": 10.0}

# Malaysian BMI goal (below 23 kg/m²); the card's own cut-off is 25.
BMI_GOAL = 23.0

# mg/dL per mmol/L.
CHOLESTEROL_MG_PER_MMOL = 38.67
GLUCOSE_MG_PER_MMOL = 18.0


@dataclass(frozen=True)
class BpTarget:
    systolic: int
    diastolic: int
    label: str
    source: str


def bp_target_for(diabetes_history: str | None) -> BpTarget:
    """BP target from what the intake knows. Heart, kidney and stroke history are not asked, so the general
    target is used with "your doctor may set a lower one".

    Checked in the Malaysian Hypertension CPG 2018 PDF: below 140/90 under age 80 (section 5.1c, p.45), below
    140/80 with diabetes (p.62). The CPG's below 150/90 from age 80 (p.45) is not applied here.
    """
    if diabetes_history == "yes":
        return BpTarget(140, 80, "below 140/80", "Target for people with diabetes (Malaysian Hypertension CPG 2018, p.62).")
    return BpTarget(140, 90, "below 140/90", "Target for most adults under 80 (Malaysian Hypertension CPG 2018, p.45). Your doctor may set a lower one.")


def bmi_for(weight_kg: float | None, height_cm: float | None) -> float | None:
    if not weight_kg or not height_cm:
        return None
    return weight_kg / (height_cm / 100) ** 2


def weight_for_bmi(bmi: float, height_cm: float) -> float:
    """Weight (kg, one decimal) for a BMI at a height, rounded down so it stays just below that BMI."""
    return int(bmi * (height_cm / 100) ** 2 * 10) / 10
