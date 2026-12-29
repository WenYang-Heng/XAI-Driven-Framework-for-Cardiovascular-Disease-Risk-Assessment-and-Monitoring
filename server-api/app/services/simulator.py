"""Lifestyle simulator: what-if scenarios scored by the 8-rule FasterRisk patient card (server-ml).

Only the card's changeable lines can move the estimate: smoking (10+ a day), diastolic BP (100+),
BMI (25+), total cholesterol (200+) and blood sugar (126+). Sex, age and a hypertension diagnosis
are fixed. Habits the card does not use (activity, alcohol) are reported as unscored changes.

Scoring always goes through server-ml; there is no fallback formula, so every number on the page
comes from the same card as the Risk Explorer. Two calls per scenario:
  1. baseline, scenario and each change on its own (for ranking);
  2. the best achievable estimate (needs the card's cut-offs from call 1) and the cumulative pathway.
"""

import math
from typing import Any

import httpx

from app.models import (
    PatientAssessmentRequest,
    PatientSimulationBest,
    PatientSimulationCardLine,
    PatientSimulationChange,
    PatientSimulationCrossing,
    PatientSimulationPathwayStep,
    PatientSimulationPoint,
    PatientSimulationRequest,
    PatientSimulationResponse,
)
from app.services import ml_client, score_card, tehran_what_if
from app.services.lab_units import cholesterol_mmol, cholesterol_text, in_mmol


# Factor key -> (label, intake fields). The order is also the last tie-break when ranking changes.
LEVERS: dict[str, tuple[str, tuple[str, ...]]] = {
    "smoking": ("Smoking", ("smoking_status", "cigarettes_per_day")),
    "blood_pressure": ("Blood pressure", ("bp_input_type", "systolic_bp", "diastolic_bp", "bp_category")),
    "weight": ("Body weight", ("weight", "weight_category")),
    "cholesterol": ("Cholesterol level", ("cholesterol_input_type", "total_cholesterol", "cholesterol_category")),
    "glucose": ("Blood sugar level", ("glucose_category",)),
}
UNSCORED_LEVERS: dict[str, tuple[str, ...]] = {
    "activity": ("activity_level",),
    "alcohol": ("alcohol_intake",),
}
# Card field -> factor key, for the lines a patient can change.
MODIFIABLE_FIELDS = {"cigsPerDay": "smoking", "diaBP": "blood_pressure", "BMI": "weight", "totChol": "cholesterol", "glucose": "glucose"}
FIXED_FIELD_FACTORS = {"male": "sex", "age": "age", "prevalentHyp": "blood_pressure"}

# A line that flips on a change this small is flagged, so the page can say a minor change moved a
# whole line (e.g. BMI 25.1 -> 24.9). Only for fields the patient enters as numbers.
SMALL_CROSSING_MARGIN = {"BMI": 1.0, "diaBP": 5.0, "totChol": 10.0}

RISK_THRESHOLDS = {"moderate": 0.10, "high": 0.20}
MODEL_NAME = "FasterRisk score card (8 rules)"
DISCLAIMER = "Projected scenarios are estimates from a points-based score, not guaranteed outcomes or a medical diagnosis."


class ScoringUnavailable(Exception):
    """server-ml could not score the scenario (down, server error or an unexpected response)."""


class ScoringRejected(Exception):
    """server-ml rejected the card inputs (4xx): retrying will not help."""


class NoPercentage(Exception):
    """This check-in has no percentage to start from: earlier heart disease or stroke, or under 30."""


RESULT_KEYS = ("total_points", "risk", "risk_level", "breakdown")


async def simulate(request: PatientSimulationRequest) -> PatientSimulationResponse:
    if request.baseline.risk_model:
        return await tehran_what_if.simulate(request)
    baseline_inputs, baseline_missing = score_card.card_inputs(request.baseline)
    scenario_inputs, scenario_missing = score_card.card_inputs(request.scenario)
    # Both sides count: a scenario compared against a baseline built on stand-ins is no surer than it.
    missing = list(dict.fromkeys(baseline_missing + scenario_missing))

    changed = [lever for lever, (_, fields) in LEVERS.items() if _differs(request, fields)]
    singles = {lever: _with_lever(request.baseline, request.scenario, lever) for lever in changed}

    first = await _score({
        "baseline": baseline_inputs,
        "scenario": scenario_inputs,
        **{f"only:{lever}": score_card.card_inputs(single)[0] for lever, single in singles.items()},
    })
    baseline, scenario = first["baseline"], first["scenario"]

    changes = _ranked_changes(request, changed, singles, first, baseline_inputs)
    best_inputs = _best_achievable_inputs(baseline_inputs, baseline["breakdown"])

    applied = request.baseline
    pathway_inputs: dict[str, dict[str, Any]] = {}
    for change in changes:
        applied = _with_lever(applied, request.scenario, change.lever)
        pathway_inputs[f"step:{change.lever}"] = score_card.card_inputs(applied)[0]
    second = await _score({"best": best_inputs, **pathway_inputs})

    pathway = []
    previous = baseline["risk"]
    for change in changes:
        step = second[f"step:{change.lever}"]
        pathway.append(
            PatientSimulationPathwayStep(
                lever=change.lever,
                label=change.label,
                risk_score=step["risk"],
                risk_percentage=_percent(step["risk"]),
                risk_change=round(step["risk"] - previous, 4),
            )
        )
        previous = step["risk"]

    crossings = [
        crossing
        for change in changes
        for crossing in _small_crossings(
            change.lever, baseline_inputs, first[f"only:{change.lever}"], baseline["breakdown"], _single_inputs(singles, change.lever)
        )
    ]
    flagged = {crossing.lever for crossing in crossings}
    changes = [change.model_copy(update={"small_crossing": change.lever in flagged}) for change in changes]

    best = second["best"]
    return PatientSimulationResponse(
        card_version=score_card.CARD_VERSION,
        baseline=_point(baseline),
        scenario=_point(scenario),
        risk_change=round(scenario["risk"] - baseline["risk"], 4),
        baseline_risk=baseline["risk"],
        scenario_risk=scenario["risk"],
        best_achievable_risk=best["risk"],
        best_achievable=PatientSimulationBest(
            risk_score=best["risk"],
            risk_percentage=_percent(best["risk"]),
            risk_category=best["risk_level"],
            total_points=best["total_points"],
            with_your_doctor=_needs_doctor(request.baseline, baseline["breakdown"]),
        ),
        delta_pp=round((scenario["risk"] - baseline["risk"]) * 100, 1),
        small_crossing=bool(crossings),
        small_crossings=crossings,
        card_lines=_card_lines(baseline["breakdown"], scenario["breakdown"]),
        unscored_changes=[lever for lever, fields in UNSCORED_LEVERS.items() if _differs(request, fields)],
        changes=changes,
        pathway=pathway,
        risk_thresholds=dict(RISK_THRESHOLDS),
        model_name=MODEL_NAME,
        confidence_level="high" if not missing else "medium" if len(missing) == 1 else "low",
        missing_inputs=missing,
        disclaimer=DISCLAIMER,
    )


async def _score(scenarios: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    try:
        results = await ml_client.score_card_scenarios(scenarios)
    except httpx.HTTPStatusError as error:
        if 400 <= error.response.status_code < 500:
            raise ScoringRejected(str(error)) from error
        raise ScoringUnavailable(str(error)) from error
    except Exception as error:  # network error or a body that is not the expected JSON
        raise ScoringUnavailable(str(error)) from error

    for name in scenarios:
        result = results.get(name) if isinstance(results, dict) else None
        if not isinstance(result, dict) or any(key not in result for key in RESULT_KEYS) or not isinstance(result["breakdown"], list):
            raise ScoringUnavailable(f"server-ml returned no usable result for {name!r}")
    return results


def _differs(request: PatientSimulationRequest, fields: tuple[str, ...]) -> bool:
    return any(getattr(request.baseline, field) != getattr(request.scenario, field) for field in fields)


def _with_lever(current: PatientAssessmentRequest, scenario: PatientAssessmentRequest, lever: str) -> PatientAssessmentRequest:
    return current.model_copy(update={field: getattr(scenario, field) for field in LEVERS[lever][1]})


def _single_inputs(singles: dict[str, PatientAssessmentRequest], lever: str) -> dict[str, Any]:
    return score_card.card_inputs(singles[lever])[0]


def _ranked_changes(
    request: PatientSimulationRequest,
    changed: list[str],
    singles: dict[str, PatientAssessmentRequest],
    scored: dict[str, dict[str, Any]],
    baseline_inputs: dict[str, Any],
) -> list[PatientSimulationChange]:
    """Where to start: most points removed first; ties by distance to the cut-off, then LEVERS order."""
    baseline = scored["baseline"]
    order = list(LEVERS)
    rows = []
    for lever in changed:
        alone = scored[f"only:{lever}"]
        points_removed = baseline["total_points"] - alone["total_points"]
        key = (-points_removed, _distance_to_cut_off(lever, baseline_inputs, baseline["breakdown"]), order.index(lever))
        rows.append((key, lever, alone, points_removed))
    rows.sort(key=lambda row: row[0])

    return [
        PatientSimulationChange(
            lever=lever,
            label=LEVERS[lever][0],
            from_value=_describe(lever, request.baseline),
            to_value=_describe(lever, singles[lever]),
            risk_score_alone=alone["risk"],
            risk_change_alone=round(alone["risk"] - baseline["risk"], 4),
            points_removed=points_removed,
            effect=(points_removed < 0) - (points_removed > 0),
            rank=rank,
        )
        for rank, (_, lever, alone, points_removed) in enumerate(rows, start=1)
    ]


def _distance_to_cut_off(lever: str, inputs: dict[str, Any], breakdown: list[dict[str, Any]]) -> float:
    """How far above its cut-off the patient's value is (relative); smaller = closer = first.

    Stopping smoking is one step, so it counts as 0. A lever whose line does not apply gets infinity.
    """
    for line in breakdown:
        if MODIFIABLE_FIELDS.get(line["field"]) != lever or not line["applies"]:
            continue
        if line["field"] == "cigsPerDay":
            return 0.0
        return (float(inputs[line["field"]]) - line["threshold"]) / line["threshold"]
    return math.inf


def _best_achievable_inputs(inputs: dict[str, Any], breakdown: list[dict[str, Any]]) -> dict[str, Any]:
    """Every changeable line that applies set just below its cut-off; fixed lines untouched.

    Blood sugar counts as removable even with diagnosed diabetes ("with your doctor").
    """
    best = dict(inputs)
    for line in breakdown:
        field = line["field"]
        if field not in MODIFIABLE_FIELDS or not line["applies"]:
            continue
        if field == "cigsPerDay":
            best["cigsPerDay"] = 0.0
            best["currentSmoker"] = 0
        else:
            best[field] = float(line["threshold"]) - 1
    return best


def _needs_doctor(baseline: PatientAssessmentRequest, breakdown: list[dict[str, Any]]) -> list[str]:
    applies = {line["field"] for line in breakdown if line["applies"]}
    needs = []
    if "diaBP" in applies:
        needs.append("blood_pressure")  # diastolic 100+ is stage 2 blood pressure
    if "glucose" in applies and baseline.diabetes_history == "yes":
        needs.append("glucose")
    return needs


def _small_crossings(
    lever: str,
    baseline_inputs: dict[str, Any],
    alone: dict[str, Any],
    baseline_breakdown: list[dict[str, Any]],
    alone_inputs: dict[str, Any],
) -> list[PatientSimulationCrossing]:
    before = {line["field"]: line for line in baseline_breakdown}
    crossings = []
    for line in alone["breakdown"]:
        field = line["field"]
        if MODIFIABLE_FIELDS.get(field) != lever or field not in SMALL_CROSSING_MARGIN:
            continue
        old, new = float(baseline_inputs[field]), float(alone_inputs[field])
        if before[field]["applies"] != line["applies"] and abs(new - old) <= SMALL_CROSSING_MARGIN[field]:
            shown = cholesterol_mmol if field == "totChol" else float  # patients read cholesterol in mmol/L
            crossings.append(
                PatientSimulationCrossing(
                    lever=lever, field=field, label=in_mmol(line["label"]), threshold=shown(line["threshold"]),
                    from_value=shown(old), to_value=shown(new),
                )
            )
    return crossings


def _card_lines(baseline: list[dict[str, Any]], scenario: list[dict[str, Any]]) -> list[PatientSimulationCardLine]:
    scenario_applies = {(line["field"], line["threshold"]): line["applies"] for line in scenario}
    return [
        PatientSimulationCardLine(
            factor=MODIFIABLE_FIELDS.get(line["field"]) or FIXED_FIELD_FACTORS.get(line["field"], line["field"]),
            field=line["field"],
            label=line["label"],
            threshold=line["threshold"],
            points=line["points"],
            modifiable=line["field"] in MODIFIABLE_FIELDS,
            baseline_applies=line["applies"],
            scenario_applies=scenario_applies.get((line["field"], line["threshold"]), line["applies"]),
        )
        for line in baseline
    ]


def _point(result: dict[str, Any]) -> PatientSimulationPoint:
    return PatientSimulationPoint(
        risk_score=result["risk"],
        risk_percentage=_percent(result["risk"]),
        risk_category=result["risk_level"],
        total_points=result["total_points"],
    )


def _percent(risk: float) -> float:
    return round(risk * 100, 1)


def _describe(lever: str, request: PatientAssessmentRequest) -> str:
    if lever == "smoking":
        if request.smoking_status != "yes":
            return "non-smoker"
        return {"10_or_more": "smoker (10 or more a day)", "under_10": "smoker (under 10 a day)"}.get(
            request.cigarettes_per_day or "", "smoker"
        )
    if lever == "blood_pressure":
        if request.systolic_bp is None:
            return (request.bp_category or "unknown").replace("_", " ")
        diastolic = f"/{request.diastolic_bp:g}" if request.diastolic_bp is not None else ""
        return f"{request.systolic_bp:g}{diastolic} mmHg"
    if lever == "weight":
        return f"{request.weight:g} kg" if request.weight is not None else request.weight_category
    if lever == "cholesterol":
        if request.cholesterol_input_type == "exact" and request.total_cholesterol is not None:
            return cholesterol_text(request.total_cholesterol)
        return (request.cholesterol_category or "unknown").replace("_", " ")
    if lever == "glucose":
        return request.glucose_category.replace("_", " ")
    return ""
