"""Which modifiable risk factors an assessment flags, shared by the AI and rule-based plan generators.

Thresholds follow the Malaysian Hypertension CPG 2018 where it gives one (Table 1-A: "at risk" BP from
130/85 mmHg; Table 3-E: follow-up timing). Cholesterol and glucose use the app's own input categories.
"""

from dataclasses import dataclass, replace
from typing import Any

from app.features import TEHRAN_MODEL
from app.services.lab_units import cholesterol_mmol, cholesterol_text, in_mmol

# Order = default priority when a plan has to be cut down to five items.
FACTOR_ORDER = (
    "high_risk",
    "blood_pressure",
    "smoking",
    "cholesterol",
    "glucose",
    "activity",
    "weight",
    "alcohol",
    "missing_inputs",
)


@dataclass(frozen=True)
class RiskFactor:
    key: str
    label: str
    detail: str
    # Question used to retrieve guideline excerpts for this factor.
    guideline_query: str
    # Lower-case strings that count as the patient's own value for this factor (see personal_terms). Empty when
    # the value is unknown, so a usefulness check cannot fail an item for not quoting a value nobody has.
    personal_terms: tuple[str, ...] = ()
    # What the AI writer is told instead of `detail` when that names a condition, a medicine or a diagnosis: only what to work on.
    ai_detail: str = ""

    @property
    def for_ai(self) -> str:
        return self.ai_detail or self.detail


def flagged_factors(assessment: dict[str, Any], assessment_input: dict[str, Any]) -> list[RiskFactor]:
    found: dict[str, RiskFactor] = {}

    if assessment.get("risk_category") == "high":
        found["high_risk"] = RiskFactor(
            "high_risk",
            "High estimated risk",
            _why_high(assessment, assessment_input),
            "assess global cardiovascular risk and arrange follow-up with a healthcare provider",
            ai_detail="In the high risk category: prioritise clinical follow-up.",
        )

    bp_detail = _blood_pressure_detail(assessment_input)
    if bp_detail:
        found["blood_pressure"] = RiskFactor(
            "blood_pressure",
            "Blood pressure",
            bp_detail,
            "lifestyle changes to lower blood pressure: reduce salt, healthy eating, home blood pressure monitoring",
            ai_detail="" if bp_detail.startswith(("Reported reading", "Blood pressure reported")) else "Include blood pressure management.",
        )

    if assessment_input.get("smoking_status") == "yes":
        found["smoking"] = RiskFactor(
            "smoking", "Smoking", "Currently smokes.", "cessation of smoking and cardiovascular risk"
        )

    cholesterol = _number(assessment_input.get("total_cholesterol"))
    if assessment_input.get("cholesterol_category") in {"above_normal", "well_above_normal"} or (
        cholesterol is not None and cholesterol >= 200
    ):
        value = cholesterol_text(cholesterol) if cholesterol is not None else _words(assessment_input.get("cholesterol_category"))
        found["cholesterol"] = RiskFactor(
            "cholesterol",
            "Cholesterol",
            f"Total cholesterol reported as {value}.",
            "healthy eating pattern rich in fruit, vegetables, whole grains and legumes, reduced saturated fat",
        )

    glucose = assessment_input.get("glucose_category")
    diabetes = assessment_input.get("diabetes_history")
    if glucose in {"above_normal", "well_above_normal"} or diabetes in {"yes", "prediabetes"}:
        parts = []
        if glucose in {"above_normal", "well_above_normal"}:
            parts.append(f"blood sugar reported as {_words(glucose)}")
        if diabetes in {"yes", "prediabetes"}:
            parts.append("history of diabetes" if diabetes == "yes" else "history of prediabetes")
        found["glucose"] = RiskFactor(
            "glucose",
            "Blood sugar",
            f"{'; '.join(parts).capitalize()}.",
            "hypertension and diabetes mellitus lifestyle management",
            ai_detail=f"Blood sugar reported as {_words(glucose)}." if glucose in {"above_normal", "well_above_normal"} else "Include blood sugar management.",
        )

    if assessment_input.get("activity_level") == "low":
        found["activity"] = RiskFactor(
            "activity",
            "Physical activity",
            "Reported low physical activity.",
            "regular physical activity: moderate intensity aerobic exercise minutes per week",
        )

    weight_detail = _weight_detail(assessment_input)
    if weight_detail:
        found["weight"] = RiskFactor(
            "weight", "Body weight", weight_detail, "weight reduction effect on blood pressure"
        )

    if assessment_input.get("alcohol_intake") == "yes":
        found["alcohol"] = RiskFactor(
            "alcohol", "Alcohol", "Drinks alcohol.", "alcohol consumption limit drinks per day"
        )

    missing = assessment.get("missing_inputs") or []
    if missing:
        found["missing_inputs"] = RiskFactor(
            "missing_inputs",
            "Missing health values",
            f"Unknown at assessment time: {', '.join(_words(item) for item in missing[:6])}.",
            "home blood pressure measurement technique and recording readings",
        )

    return [
        replace(found[key], personal_terms=tuple(personal_terms(key, assessment, assessment_input)))
        for key in FACTOR_ORDER
        if key in found
    ]


_CATEGORY_TERMS = {
    "above_normal": ["above normal", "above-normal"],
    "well_above_normal": ["well above normal", "above normal", "above-normal"],
}
_MISSING_INPUT_TERMS = {
    "systolic_bp": ["blood pressure", "bp"],
    "diastolic_bp": ["blood pressure", "bp"],
    "total_cholesterol": ["cholesterol"],
    "cholesterol_category": ["cholesterol"],
    "glucose_category": ["blood sugar", "glucose"],
    "weight": ["weight"],
    "height_cm": ["height"],
    # Missing-input keys from the 8-rule score card (score_card.card_inputs).
    "bmi": ["weight", "height", "bmi"],
    "cholesterol": ["cholesterol"],
}


def personal_terms(factor_key: str, assessment: dict[str, Any], assessment_input: dict[str, Any]) -> list[str]:
    """Lower-case strings that show an item talks about *this* patient's value for a factor.

    e.g. blood pressure 145/92 -> ["145/92", "145"]; smoker -> ["smoker", "smoke", ...]; BMI 31.8 ->
    ["31.8", "bmi 32", "obese", ...]. Used only to score plans (action_plan_usefulness), never to block one.
    Returns [] when the patient's value is unknown. "bp_urgent" uses the blood pressure reading.
    """
    terms: list[str] = []
    if factor_key == "high_risk":
        score = _number(assessment.get("risk_score"))
        if score is not None:
            terms.append(f"{round(score * 100)}%")
        terms += ["high risk", "high estimated", "estimated risk is high", "estimate is high", "high estimate", "risk category is high"]
    elif factor_key in ("blood_pressure", "bp_urgent"):
        systolic = _number(assessment_input.get("systolic_bp"))
        diastolic = _number(assessment_input.get("diastolic_bp"))
        if systolic is not None:
            terms += ([f"{systolic:g}/{diastolic:g}"] if diastolic is not None else []) + [f"{systolic:g}"]
        else:
            terms += _CATEGORY_TERMS.get(str(assessment_input.get("bp_category")), [])
            if assessment_input.get("diagnosed_hypertension") == "yes":
                terms += ["diagnosed", "diagnosis of high blood pressure"]
    elif factor_key == "smoking":
        if assessment_input.get("smoking_status") == "yes":
            terms += ["smoker", "smoke", "smokes", "smoking", "cigarette", "cigarettes"]
    elif factor_key == "cholesterol":
        cholesterol = _number(assessment_input.get("total_cholesterol"))
        if cholesterol is not None:
            terms.append(f"{cholesterol_mmol(cholesterol):.1f}")
        terms += _CATEGORY_TERMS.get(str(assessment_input.get("cholesterol_category")), [])
        if terms:
            terms += ["high cholesterol", "raised cholesterol"]
    elif factor_key == "glucose":
        terms += _CATEGORY_TERMS.get(str(assessment_input.get("glucose_category")), [])
        diabetes = assessment_input.get("diabetes_history")
        if diabetes == "yes":
            terms.append("diabetes")
        elif diabetes == "prediabetes":
            terms.append("prediabetes")
        if terms:
            terms += ["high blood sugar", "raised blood sugar"]
    elif factor_key == "activity":
        if assessment_input.get("activity_level") == "low":
            terms += ["low activity", "low physical activity", "activity level is low", "activity is low",
                      "not very active", "not active", "inactive", "little activity", "low level of activity"]
    elif factor_key == "weight":
        category = assessment_input.get("weight_category")
        weight = _number(assessment_input.get("weight"))
        height = _number(assessment_input.get("height_cm"))
        if weight and height:
            bmi = weight / (height / 100) ** 2
            terms += [f"{bmi:.1f}", f"bmi {bmi:.0f}", f"bmi of {bmi:.0f}", f"bmi about {bmi:.0f}", f"{weight:g} kg", f"{weight:g}kg"]
        if category in {"overweight", "obese"} or terms:
            terms += ["overweight", "obese", "obesity", "above a healthy weight"]
    elif factor_key == "alcohol":
        if assessment_input.get("alcohol_intake") == "yes":
            terms += ["drink alcohol", "drinks alcohol", "drinking alcohol", "you drink", "your drinking", "alcohol you drink"]
    elif factor_key == "missing_inputs":
        for item in assessment.get("missing_inputs") or []:
            terms += _MISSING_INPUT_TERMS.get(str(item), [_words(item)])
    return list(dict.fromkeys(term.lower() for term in terms if term))


# Model features (as named in the SHAP explanation) -> the plan factor they belong to.
SHAP_FEATURE_TO_FACTOR = {
    "ap_hi": "blood_pressure",
    "ap_lo": "blood_pressure",
    "smoke": "smoking",
    "cholesterol": "cholesterol",
    "gluc": "glucose",
    "bmi": "weight",
    "active": "activity",
    "alco": "alcohol",
}


@dataclass(frozen=True)
class RiskDriver:
    """A modifiable factor the model's SHAP explanation says raises this user's estimate."""

    rank: int
    label: str
    importance_percentage: float | None


def shap_drivers(assessment: dict[str, Any]) -> dict[str, RiskDriver]:
    """Plan factor key -> its rank among the factors SHAP says *raise* the estimate (1 = strongest).

    Reads the assessment's stored explanation. Non-modifiable factors (age, sex) and factors that lower
    the estimate are skipped. Returns {} when the assessment has no SHAP explanation (e.g. the
    screening-formula fallback), so callers keep the guideline order.
    """
    explanation = assessment.get("explanation")
    xai = explanation.get("xai") if isinstance(explanation, dict) else None
    if isinstance(xai, dict) and xai.get("method") == "SCORE_CARD":
        return _score_card_drivers(explanation)
    if isinstance(xai, dict) and xai.get("method") == "PEER_COMPARISON":
        # The Tehran model's reasons, biggest first. HDL has no plan factor of its own.
        raising = [factor for factor in xai.get("top_factors") or [] if factor.get("feature") in FACTOR_ORDER]
        return {factor["feature"]: RiskDriver(rank=rank, label=factor["user_friendly_label"], importance_percentage=None) for rank, factor in enumerate(raising, start=1)}
    if not isinstance(xai, dict) or xai.get("method") != "SHAP":
        return {}

    drivers: dict[str, RiskDriver] = {}
    factors = [factor for factor in xai.get("top_factors") or [] if isinstance(factor, dict)]
    factors.sort(key=lambda factor: float(factor.get("importance") or 0), reverse=True)
    for factor in factors:
        key = SHAP_FEATURE_TO_FACTOR.get(str(factor.get("feature")))
        if not key or key in drivers or factor.get("direction") != "increased_risk":
            continue
        drivers[key] = RiskDriver(
            rank=len(drivers) + 1,
            label=in_mmol(str(factor.get("user_friendly_label") or key.replace("_", " "))),
            importance_percentage=factor.get("importance_percentage"),
        )
    return drivers


def _score_card_drivers(explanation: dict[str, Any]) -> dict[str, RiskDriver]:
    """Drivers for an assessment scored by the FasterRisk card: the plan factors its lines raised, heaviest first.

    Age and sex are not plan factors, so they are skipped like non-modifiable SHAP features.
    """
    card = explanation.get("score_card") if isinstance(explanation.get("score_card"), dict) else {}
    factors = [
        factor for factor in card.get("factors") or []
        if isinstance(factor, dict) and factor.get("applies") and factor.get("key") in FACTOR_ORDER
    ]
    factors.sort(key=lambda factor: float(factor.get("weight") or 0), reverse=True)
    return {
        factor["key"]: RiskDriver(rank=rank, label=in_mmol(str(factor.get("label") or factor["key"])), importance_percentage=None)
        for rank, factor in enumerate(factors, start=1)
    }


def ordered_factors(assessment: dict[str, Any], assessment_input: dict[str, Any]) -> list[RiskFactor]:
    """Flagged factors in plan order.

    1. "High estimated risk" (follow-up with a provider) stays first for safety.
    2. Then factors the SHAP explanation ranks as raising the estimate, strongest first.
    3. Then any other flagged factors in the guideline default order, with missing values last.
    """
    factors = flagged_factors(assessment, assessment_input)
    drivers = shap_drivers(assessment)

    def sort_key(factor: RiskFactor) -> tuple[int, int, int]:
        if factor.key == "high_risk":
            return (0, 0, 0)
        driver = drivers.get(factor.key)
        if driver:
            return (1, driver.rank, 0)
        return (2, 0, FACTOR_ORDER.index(factor.key))

    return sorted(factors, key=sort_key)


# Key set on a copy of the inputs (never stored or sent to the AI) when the doctor chose a follow-up timing.
DOCTOR_FOLLOW_UP_KEY = "_doctor_follow_up_timing"


def same_encounter_bp(assessment_input: dict[str, Any]) -> bool:
    """Systolic >= 210 or diastolic >= 120 mmHg, either reading on its own: the highest band of Table 3-E
    (Malaysian Hypertension CPG 2018, p.38), managed in the same visit after a repeat measurement."""
    systolic = _number(assessment_input.get("systolic_bp"))
    diastolic = _number(assessment_input.get("diastolic_bp"))
    return (systolic is not None and systolic >= 210) or (diastolic is not None and diastolic >= 120)


def bp_follow_up(assessment_input: dict[str, Any]) -> str | None:
    """When to see a healthcare provider.

    The doctor's timing from the standing instructions wins, except for a reading at or above 180/110, where the
    guideline's "within one week" always stays.
    """
    guideline = _guideline_follow_up(assessment_input)
    doctor = assessment_input.get(DOCTOR_FOLLOW_UP_KEY)
    if doctor and guideline != "within one week":
        return str(doctor)
    return guideline


def without_excluded(factors: list[RiskFactor], constraints: Any) -> list[RiskFactor]:
    """Factors/topics minus those the doctor asked to leave out (constraints.doctor.topics_exclude)."""
    excluded = set(getattr(getattr(constraints, "doctor", None), "topics_exclude", None) or [])
    return [factor for factor in factors if factor.key not in excluded]


def _guideline_follow_up(assessment_input: dict[str, Any]) -> str | None:
    """Follow-up timing from Table 3-E of the Malaysian Hypertension CPG 2018, for an exact reading."""
    systolic = _number(assessment_input.get("systolic_bp"))
    diastolic = _number(assessment_input.get("diastolic_bp"))
    if systolic is None:
        return None
    dia = diastolic if diastolic is not None else 0

    if systolic >= 180 or dia >= 110:
        return "within one week"
    if systolic >= 160 or dia >= 100:
        return "within one month"
    if systolic >= 140 or dia >= 90:
        return "within two months"
    if systolic >= 120 or dia >= 80:
        return "within 3 to 6 months"
    return None


def bp_reading(assessment_input: dict[str, Any]) -> str | None:
    systolic = _number(assessment_input.get("systolic_bp"))
    if systolic is None:
        return None
    diastolic = _number(assessment_input.get("diastolic_bp"))
    return f"{systolic:g}/{diastolic:g} mmHg" if diastolic is not None else f"{systolic:g} mmHg systolic"


def _why_high(assessment: dict[str, Any], assessment_input: dict[str, Any]) -> str:
    """The category can come from a rule (clinical_safety.py) instead of the estimate."""
    if "yes" in (assessment_input.get("earlier_heart_disease"), assessment_input.get("earlier_stroke")):
        return "Reported an earlier heart condition or stroke."
    score = _number(assessment.get("risk_score"))
    if assessment.get("prediction_method") == TEHRAN_MODEL and (score is None or score < 0.2):
        return "The app places reported diabetes in its high risk category." if assessment_input.get("diabetes_history") == "yes" else "A very high blood pressure reading puts this check-in in the high risk category."
    return "The screening model estimated a high cardiovascular risk."


def _blood_pressure_detail(assessment_input: dict[str, Any]) -> str | None:
    systolic = _number(assessment_input.get("systolic_bp"))
    diastolic = _number(assessment_input.get("diastolic_bp"))
    if systolic is not None:
        if systolic >= 130 or (diastolic is not None and diastolic >= 85):
            band = (
                "at or above the 140/90 mmHg level the Malaysian CPG uses to define hypertension "
                "(a single reading does not confirm it)"
                if systolic >= 140 or (diastolic or 0) >= 90
                else "in the 'at risk' band of the Malaysian CPG classification"
            )
            return f"Reported reading {bp_reading(assessment_input)}, {band}."
    category = assessment_input.get("bp_category")
    if systolic is None and category in {"above_normal", "well_above_normal"}:
        return f"Blood pressure reported as {_words(category)} (no exact reading)."
    if assessment_input.get("diagnosed_hypertension") == "yes":
        return "Reports a previous diagnosis of high blood pressure."
    if assessment_input.get("bp_medication") == "yes":
        return "Takes blood pressure medicine."
    return None


def _weight_detail(assessment_input: dict[str, Any]) -> str | None:
    category = assessment_input.get("weight_category")
    if category in {"overweight", "obese"}:
        return f"Weight category reported as {category}."
    weight = _number(assessment_input.get("weight"))
    height = _number(assessment_input.get("height_cm"))
    if weight and height:
        bmi = weight / (height / 100) ** 2
        if bmi >= 25:
            return f"Estimated BMI about {bmi:.1f} kg/m2 from reported height and weight."
    return None


def _number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _words(value: Any) -> str:
    return str(value or "unknown").replace("_", " ")
