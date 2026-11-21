from app.models import (
    PatientAssessmentPrediction,
    PatientAssessmentRequest,
    PatientSimulationChange,
    PatientSimulationPathwayStep,
    PatientSimulationPoint,
    PatientSimulationRequest,
    PatientSimulationResponse,
)


BP_CATEGORY_VALUES = {
    "normal": 115.0,
    "above_normal": 135.0,
    "well_above_normal": 155.0,
}

CHOLESTEROL_CATEGORY_VALUES = {
    "normal": 170.0,
    "above_normal": 220.0,
    "well_above_normal": 260.0,
}


def predict_patient_risk(request: PatientAssessmentRequest) -> PatientAssessmentPrediction:
    systolic_bp, bp_missing, bp_estimated = _resolve_bp(request)
    cholesterol, cholesterol_missing, cholesterol_estimated = _resolve_cholesterol(request)

    missing_inputs = []
    if bp_missing:
        missing_inputs.append("blood_pressure")
    if cholesterol_missing:
        missing_inputs.append("cholesterol")
    if request.diabetes_history == "unsure":
        missing_inputs.append("diabetes_history")
    if request.weight_category == "unsure" and request.weight is None:
        missing_inputs.append("weight_status")

    points = 0.0
    points += max(0.0, (request.age - 35) * 0.08)
    points += 0.9 if request.sex == "male" else 0.35
    points += max(0.0, (systolic_bp - 115) * 0.055)
    points += max(0.0, (cholesterol - 170) * 0.018)
    points += _diabetes_points(request.diabetes_history)
    points += _smoking_points(request.smoking_status)
    points += _activity_points(request.activity_level)
    points += _weight_points(request.weight_category, request.weight)

    risk_score = round(min(0.95, max(0.03, points / 16)), 4)
    risk_level = _risk_level(risk_score)
    confidence_level = _confidence_level(request, missing_inputs)
    explanation = _explanation(
        request,
        risk_level,
        systolic_bp,
        cholesterol,
        bp_estimated,
        cholesterol_estimated,
        missing_inputs,
    )

    return PatientAssessmentPrediction(
        risk_score=risk_score,
        risk_level=risk_level,
        confidence_level=confidence_level,
        prediction_method="framingham_ascvd_inspired_screening_v1",
        estimated_inputs={
            "systolic_bp": round(systolic_bp, 1),
            "total_cholesterol": round(cholesterol, 1),
        },
        missing_inputs=missing_inputs,
        explanation=explanation,
    )


# Fields each what-if lever controls (mirrors the levers in server-ml's simulator).
SIMULATION_LEVERS: dict[str, tuple[str, tuple[str, ...]]] = {
    "blood_pressure": ("Blood pressure", ("bp_input_type", "systolic_bp", "diastolic_bp", "bp_category")),
    "weight": ("Weight / BMI", ("weight", "weight_category")),
    "cholesterol": ("Cholesterol level", ("cholesterol_input_type", "total_cholesterol", "cholesterol_category")),
    "glucose": ("Blood sugar level", ("glucose_category", "diabetes_history")),
    "smoking": ("Smoking status", ("smoking_status",)),
    "activity": ("Physical activity", ("activity_level",)),
    "alcohol": ("Alcohol intake", ("alcohol_intake",)),
}


def simulate_patient_risk(request: PatientSimulationRequest, fallback_reason: str | None = None) -> PatientSimulationResponse:
    """Screening-formula what-if simulation, used when server-ml is unavailable."""
    baseline = predict_patient_risk(request.baseline)
    scenario = predict_patient_risk(request.scenario)

    changes = []
    for lever, (label, fields) in SIMULATION_LEVERS.items():
        if all(getattr(request.baseline, field) == getattr(request.scenario, field) for field in fields):
            continue
        single = request.baseline.model_copy(update={field: getattr(request.scenario, field) for field in fields})
        single_score = predict_patient_risk(single).risk_score
        changes.append(
            PatientSimulationChange(
                lever=lever,
                label=label,
                from_value=_describe_lever(lever, request.baseline),
                to_value=_describe_lever(lever, request.scenario),
                risk_score_alone=single_score,
                risk_change_alone=round(single_score - baseline.risk_score, 4),
            )
        )
    changes.sort(key=lambda change: change.risk_change_alone)

    # Best-first pathway: apply changes cumulatively in the order above, re-scoring each step.
    pathway = []
    previous = baseline.risk_score
    applied_fields: dict = {}
    for change in changes:
        applied_fields.update({field: getattr(request.scenario, field) for field in SIMULATION_LEVERS[change.lever][1]})
        score = predict_patient_risk(request.baseline.model_copy(update=applied_fields)).risk_score
        pathway.append(
            PatientSimulationPathwayStep(
                lever=change.lever,
                label=change.label,
                risk_score=score,
                risk_percentage=round(score * 100, 1),
                risk_change=round(score - previous, 4),
            )
        )
        previous = score

    return PatientSimulationResponse(
        prediction_source="screening_fallback",
        fallback_reason=fallback_reason,
        baseline=_simulation_point(baseline),
        scenario=_simulation_point(scenario),
        risk_change=round(scenario.risk_score - baseline.risk_score, 4),
        changes=changes,
        pathway=pathway,
        risk_thresholds=dict(RISK_THRESHOLDS),
        model_name="Screening formula (fallback)",
        confidence_level=scenario.confidence_level,
        missing_inputs=scenario.missing_inputs,
        disclaimer="Projected scenarios are screening estimates, not guaranteed outcomes or a medical diagnosis.",
    )


def _simulation_point(prediction: PatientAssessmentPrediction) -> PatientSimulationPoint:
    return PatientSimulationPoint(
        risk_score=prediction.risk_score,
        risk_percentage=round(prediction.risk_score * 100, 1),
        risk_category=prediction.risk_level,
    )


def _describe_lever(lever: str, request: PatientAssessmentRequest) -> str:
    if lever == "blood_pressure":
        if request.systolic_bp is None:
            return (request.bp_category or "unknown").replace("_", " ")
        diastolic = f"/{request.diastolic_bp:g}" if request.diastolic_bp is not None else ""
        return f"{request.systolic_bp:g}{diastolic} mmHg"
    if lever == "weight":
        return f"{request.weight:g} kg" if request.weight is not None else request.weight_category
    if lever == "cholesterol":
        if request.cholesterol_input_type == "exact" and request.total_cholesterol is not None:
            return f"{request.total_cholesterol:g} mg/dL"
        return (request.cholesterol_category or "unknown").replace("_", " ")
    if lever == "glucose":
        return request.glucose_category.replace("_", " ")
    if lever == "smoking":
        return "smoker" if request.smoking_status == "yes" else "non-smoker"
    if lever == "activity":
        return "not active" if request.activity_level == "low" else "active"
    if lever == "alcohol":
        return "drinks alcohol" if request.alcohol_intake == "yes" else "no alcohol"
    return ""


def _resolve_bp(request: PatientAssessmentRequest) -> tuple[float, bool, bool]:
    if request.bp_input_type == "exact" and request.systolic_bp is not None:
        return request.systolic_bp, False, False
    if request.bp_input_type == "category" and request.bp_category:
        return BP_CATEGORY_VALUES[request.bp_category], False, True
    return 125.0, True, True


def _resolve_cholesterol(request: PatientAssessmentRequest) -> tuple[float, bool, bool]:
    if request.cholesterol_input_type == "exact" and request.total_cholesterol is not None:
        return request.total_cholesterol, False, False
    if request.cholesterol_input_type == "category" and request.cholesterol_category:
        return CHOLESTEROL_CATEGORY_VALUES[request.cholesterol_category], False, True
    return 200.0, True, True


def _diabetes_points(value: str) -> float:
    return {
        "no": 0.0,
        "prediabetes": 1.1,
        "yes": 2.2,
        "unsure": 0.6,
    }[value]


def _smoking_points(value: str) -> float:
    return {
        "no": 0.0,
        "yes": 2.4,
    }[value]


def _activity_points(value: str) -> float:
    return {
        "high": 0.0,
        "medium": 0.7,
        "low": 1.6,
    }[value]


def _weight_points(category: str, weight: float | None) -> float:
    if category == "healthy":
        return 0.0
    if category == "overweight":
        return 0.8
    if category == "obese":
        return 1.6
    if weight is not None and weight >= 90:
        return 0.8
    return 0.3


RISK_THRESHOLDS = {"moderate": 0.25, "high": 0.55}


def _risk_level(score: float) -> str:
    if score >= RISK_THRESHOLDS["high"]:
        return "high"
    if score >= RISK_THRESHOLDS["moderate"]:
        return "moderate"
    return "low"


def _confidence_level(request: PatientAssessmentRequest, missing_inputs: list[str]) -> str:
    exact_count = sum(
        [
            request.bp_input_type == "exact",
            request.cholesterol_input_type == "exact",
            request.diabetes_history != "unsure",
            request.weight_category != "unsure" or request.weight is not None,
        ]
    )
    if len(missing_inputs) >= 3:
        return "low"
    if exact_count >= 3 and not missing_inputs:
        return "high"
    return "medium"


def _explanation(
    request: PatientAssessmentRequest,
    risk_level: str,
    systolic_bp: float,
    cholesterol: float,
    bp_estimated: bool,
    cholesterol_estimated: bool,
    missing_inputs: list[str],
) -> list[str]:
    messages = [f"The assessment estimates a {risk_level} cardiovascular risk level from patient-friendly inputs."]

    if systolic_bp >= 140:
        messages.append("Blood pressure is a major contributor in this estimate.")
    elif systolic_bp >= 130:
        messages.append("Blood pressure is slightly above the usual healthy range.")

    if cholesterol >= 240:
        messages.append("Cholesterol is a major contributor in this estimate.")
    elif cholesterol >= 200:
        messages.append("Cholesterol is above the usual healthy range.")

    if request.smoking_status == "yes":
        messages.append("Current smoking increases the estimated risk.")
    if request.diabetes_history in ("prediabetes", "yes"):
        messages.append("Diabetes or prediabetes history increases the estimated risk.")
    if request.activity_level == "low":
        messages.append("Low activity level is treated as a modifiable risk factor.")

    if bp_estimated:
        messages.append("Blood pressure was estimated from a category or fallback value.")
    if cholesterol_estimated:
        messages.append("Cholesterol was estimated from a category or fallback value.")
    if missing_inputs:
        messages.append("Missing or uncertain inputs lower confidence in this estimate.")

    messages.append("This screening estimate supports health awareness and is not a medical diagnosis.")
    return messages
