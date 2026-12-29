"""What-ifs on the clinicians' Tehran model, for the simulator page and the chat.

The model reads smoking (yes or no), the top blood pressure number, total cholesterol and fasting glucose, so only those can move the
estimate, and they move it gradually: there are no cut-offs. HDL, blood pressure medicine and diagnoses are read too, but they
are not something to try out. Weight, activity, alcohol and the number of cigarettes are not read at all: the chat gives advice on
them and says that the number stays. Every figure comes from server-ml; nothing is estimated here.

There is no "best achievable": that needs agreed targets for each reading, and none have been confirmed by a clinician.
"""

from dataclasses import replace
from typing import Any

import httpx

from app.features import TEHRAN_MODEL
from app.models import (
    ChatbotWhatIfChange,
    PatientAssessmentRequest,
    PatientSimulationChange,
    PatientSimulationPoint,
    PatientSimulationRequest,
    PatientSimulationResponse,
)
from app.services import chatbot_what_if, chatbot_what_if_meaning, clinical_safety, ml_client, patient_risk
from app.services.chatbot_what_if import CHOLESTEROL_CHIP, Chip, Clarification, ParsedWhatIf
from app.services.lab_units import cholesterol_text, glucose_text
from app.services.patient_targets import CARD_CUT_OFFS, bp_target_for

LEVERS: dict[str, tuple[str, tuple[str, ...]]] = {
    "smoking": ("Smoking", ("smoking_status", "cigarettes_per_day")),
    "blood_pressure": ("Blood pressure", ("systolic_bp", "diastolic_bp")),
    "cholesterol": ("Cholesterol level", ("total_cholesterol",)),
    "glucose": ("Blood sugar level", ("fasting_glucose", "glucose_category")),
}
UNSCORED = {"weight": ("weight", "weight_category"), "activity": ("activity_level",), "alcohol": ("alcohol_intake",)}
# "Normal" as the check-in's ranges have it: just under 5.2 and 5.6 mmol/L.
NORMAL_CHOLESTEROL, NORMAL_GLUCOSE = 197.0, 99.0
DISCLAIMER = "Projected scenarios are model estimates, not guaranteed outcomes or a medical diagnosis."

BEST_TEXT = (
    "There is no agreed \"best\" level to put into this estimate, so I can't give one lowest number. You can try changes one at a time or "
    "together to see what each does."
)
CUT_DOWN_TEXT = (
    "This estimate only knows whether you smoke, not how much, so I can't show the effect of cutting down. Stopping completely is what "
    "helps your heart most."
)
UNSUPPORTED = {
    "hdl": "HDL is part of your estimate, but it is kept as it is in a what-if, because there is no simple change that sets it.",
    "body_fat": "This estimate doesn't use body fat, so a change in it doesn't move the number. It can still matter for your health.",
    "waist": "This estimate doesn't use waist size, so a change in it doesn't move the number. It can still matter for your health.",
}
NO_PERCENTAGE = {
    "established": (
        "Your check-in has no percentage, because you reported a previous heart condition or stroke, so there is no number to try changes "
        "on. Healthy habits and your treatment still matter: please go through them with your healthcare professional."
    ),
    "too_young": (
        f"Your check-in has no percentage, because the study behind the estimate only included people aged {clinical_safety.MINIMUM_AGE} "
        "and above, so there is no number to try changes on. Healthy habits still help your heart at your age."
    ),
    "no_percentage": (
        "Your check-in has no percentage, so there is no number to try changes on. Your result page says more. Healthy habits still help your heart."
    ),
}


def why_no_percentage(explained: dict[str, Any]) -> str:
    """The key in NO_PERCENTAGE, only from the reasons saved with the check-in. The category says nothing about it: diabetes or a very
    high reading also makes someone under 30 High, and a history nobody reported must never be named."""
    codes = {alert.get("code") for alert in explained.get("alerts") or []}
    return "established" if "established_cvd" in codes else "too_young" if "not_enough_data" in codes else "no_percentage"


# ---------- scoring ----------


async def simulate(request: PatientSimulationRequest) -> PatientSimulationResponse:
    from app.services import simulator  # it hands Tehran check-ins over to this module

    before = patient_risk.features(request.baseline)
    if not clinical_safety.assess(before, "low")["score_applies"]:
        raise simulator.NoPercentage
    changed = [lever for lever, (_, fields) in LEVERS.items() if _differs(request, fields)]
    singles = {
        lever: request.baseline.model_copy(update={field: getattr(request.scenario, field) for field in LEVERS[lever][1]}) for lever in changed
    }
    people = {"baseline": request.baseline, "scenario": request.scenario, **{f"only:{lever}": person for lever, person in singles.items()}}
    scored = await _score({name: patient_risk.features(person) for name, person in people.items()})

    baseline, scenario = scored["baseline"]["risk_score"], scored["scenario"]["risk_score"]
    ranked = sorted(changed, key=lambda lever: (scored[f"only:{lever}"]["risk_score"], changed.index(lever)))
    return PatientSimulationResponse(
        prediction_source=TEHRAN_MODEL,
        card_version=scored["baseline"]["model_version"],
        baseline=_point(scored["baseline"], before),
        scenario=_point(scored["scenario"], patient_risk.features(request.scenario)),
        risk_change=round(scenario - baseline, 4),
        baseline_risk=baseline,
        scenario_risk=scenario,
        best_achievable_risk=None,
        best_achievable=None,
        delta_pp=round((scenario - baseline) * 100, 1),
        unscored_changes=[habit for habit, fields in UNSCORED.items() if _differs(request, fields)],
        changes=[
            _change(lever, rank, request.baseline, singles[lever], scored[f"only:{lever}"]["risk_score"], baseline)
            for rank, lever in enumerate(ranked, start=1)
        ],
        model_name="Tehran model",
        confidence_level=None,
        missing_inputs=[],
        disclaimer=DISCLAIMER,
    )


async def _score(scenarios: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    from app.services import simulator

    try:
        results = await ml_client.tehran_scenarios(scenarios)
        return {name: {key: results[name][key] for key in ("risk_score", "risk_level", "model_version")} for name in scenarios}
    except httpx.HTTPStatusError as error:
        if 400 <= error.response.status_code < 500:
            raise simulator.ScoringRejected(str(error)) from error
        raise simulator.ScoringUnavailable(str(error)) from error
    except Exception as error:  # network error or a body that is not the expected JSON
        raise simulator.ScoringUnavailable(str(error)) from error


def _differs(request: PatientSimulationRequest, fields: tuple[str, ...]) -> bool:
    return any(getattr(request.baseline, field) != getattr(request.scenario, field) for field in fields)


def _point(result: dict[str, Any], features: dict[str, Any]) -> PatientSimulationPoint:
    """The clinicians' category: a rule (diabetes, a very high reading) can put someone in High whatever the percentage."""
    return PatientSimulationPoint(
        risk_score=result["risk_score"],
        risk_percentage=_percent(result["risk_score"]),
        risk_category=clinical_safety.assess(features, result["risk_level"])["risk_category"],
    )


def _percent(risk: float) -> float:
    return round(risk * 100, 1)


def _change(
    lever: str, rank: int, baseline: PatientAssessmentRequest, changed: PatientAssessmentRequest, alone: float, now: float
) -> PatientSimulationChange:
    moved = _percent(alone) - _percent(now)
    return PatientSimulationChange(
        lever=lever,
        label=LEVERS[lever][0],
        from_value=_describe(lever, baseline),
        to_value=_describe(lever, changed),
        risk_score_alone=alone,
        risk_change_alone=round(alone - now, 4),
        effect=(moved > 0) - (moved < 0),
        rank=rank,
    )


def _describe(lever: str, person: PatientAssessmentRequest) -> str:
    if lever == "smoking":
        return "smoker" if person.smoking_status == "yes" else "non-smoker"
    if lever == "blood_pressure":
        return f"{person.systolic_bp:g}/{person.diastolic_bp:g} mmHg"
    return cholesterol_text(person.total_cholesterol) if lever == "cholesterol" else glucose_text(person.fasting_glucose)


# ---------- reading a what-if ----------


def adapt(parsed: ParsedWhatIf, baseline: PatientAssessmentRequest | None) -> ParsedWhatIf:
    """The parser was written for the score card. This leaves only what the model can score, as exact readings."""
    levers, clarify, explanations = dict(parsed.levers), [], []
    about_weight = levers.pop("weight", None) is not None
    for item in parsed.clarify:
        if item.lever == "weight":
            about_weight = True
        else:
            clarify.append(item)
            if item.reason == "cut_down":
                explanations.append(CUT_DOWN_TEXT)
    known = {text: UNSUPPORTED[key] for key, (_, text) in chatbot_what_if_meaning.UNSUPPORTED.items() if key in UNSUPPORTED}
    explanations = [known.get(text, text) for text in parsed.explanations] + explanations
    if parsed.best_achievable:
        explanations.append(BEST_TEXT)

    if "category" in (spec := levers.get("cholesterol", {})):
        if spec["category"] == "normal":
            levers["cholesterol"] = {"mgdl": _no_higher(NORMAL_CHOLESTEROL, baseline and baseline.total_cholesterol)}
        else:
            del levers["cholesterol"]
            clarify.append(Clarification("cholesterol", "vague"))
    if "category" in (spec := levers.get("glucose", {})):
        if parsed.glucose_mgdl is not None:
            levers["glucose"] = {"mgdl": parsed.glucose_mgdl}
        elif spec["category"] == "normal":
            levers["glucose"] = {"mgdl": _no_higher(NORMAL_GLUCOSE, baseline and baseline.fasting_glucose)}
        else:
            del levers["glucose"]
            clarify.append(Clarification("glucose", "vague"))
    unscored = [*(["weight"] if about_weight else []), *(habit for habit in parsed.unscored if habit != "weight")]
    return replace(parsed, levers=levers, clarify=clarify, explanations=explanations, unscored=unscored, best_achievable=False)


def _no_higher(target: float, saved: float | None) -> float:
    return target if saved is None else min(target, float(saved))


def lab_updates(levers: dict[str, dict[str, Any]], baseline: PatientAssessmentRequest) -> dict[str, Any]:
    """The scenario's readings. One that shows the same number as the saved reading is the saved reading."""
    update: dict[str, Any] = {}
    if (mgdl := levers.get("cholesterol", {}).get("mgdl")) is not None:
        saved = baseline.total_cholesterol
        update["total_cholesterol"] = saved if cholesterol_text(mgdl) == cholesterol_text(saved) else mgdl
    if (mgdl := levers.get("glucose", {}).get("mgdl")) is not None and baseline.diabetes_history != "yes":
        saved = baseline.fasting_glucose
        update["fasting_glucose"] = value = saved if glucose_text(mgdl) == glucose_text(saved) else mgdl
        update["glucose_category"] = patient_risk.glucose_range(value)
    return update


# ---------- wording ----------


def chips(baseline: PatientAssessmentRequest | None) -> list[Chip]:
    """One change per reading that is above its usual limit, never a promise that it is the right target for this patient."""
    if baseline is None:
        return []
    items = []
    if baseline.smoking_status == "yes":
        items.append(Chip("Quit smoking", "What if I quit smoking?"))
    target = bp_target_for(baseline.diabetes_history)
    if baseline.systolic_bp >= target.systolic:
        items.append(Chip(f"Reach my BP target ({target.label})", "What if I reach my blood pressure target?"))
    if baseline.total_cholesterol >= CARD_CUT_OFFS["cholesterol"]:
        items.append(CHOLESTEROL_CHIP)
    if baseline.fasting_glucose >= 100 and baseline.diabetes_history != "yes":
        items.append(Chip("Blood sugar in the normal range", "What if my blood sugar is normal?"))
    return items


def usable(items: list[Chip]) -> list[Chip]:
    """The parser's suggestions without the ones this model can't answer."""
    return [
        item for item in items
        if not chatbot_what_if.BEST.search(item.message.lower()) and "weight" not in ((parsed := chatbot_what_if.parse(item.message, from_chip=True)) and parsed.levers or {})
    ]


def unchanged_reasons(result: PatientSimulationResponse, baseline: PatientAssessmentRequest, scenario: PatientAssessmentRequest) -> list[str]:
    from app.services.chatbot_what_if_view import CAN_MATTER, NOT_HARMLESS, STILL_HELPS, health_direction

    if not result.changes:
        return ["That is already the value in your check-in, so nothing changes."]
    reasons = []
    for change in result.changes:
        if change.effect:
            continue
        direction = health_direction(change.lever, baseline, scenario)
        health = NOT_HARMLESS if direction == 1 else STILL_HELPS.get(change.lever, CAN_MATTER) if direction == -1 else CAN_MATTER
        only_bottom = change.lever == "blood_pressure" and baseline.systolic_bp == scenario.systolic_bp
        why = "This estimate uses only the top number, so changing the bottom one doesn't move it." if only_bottom else "This change is too small to move the estimate."
        reasons.append(f"{why} {health}")
    return reasons


def why_text(changes: list[ChatbotWhatIfChange], lines: list[str]) -> str:
    """For "why?" about a scenario."""
    only = "\n".join(f"- {line}" for line in lines)
    single = changes[0] if len(changes) == 1 else None
    size = f" On its own, this change makes it {single.change_text.lower()}." if single and single.effect else ""
    return f"This estimate looks at all your answers together, so a bigger change in a reading usually moves it more.{size}\n\n{only}".strip()
