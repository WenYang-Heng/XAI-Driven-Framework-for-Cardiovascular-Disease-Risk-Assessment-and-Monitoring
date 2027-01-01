"""Everyday heart-health topics offered after the flagged risk factors when a plan has room.

Unlike risk factors these are not flagged from the user's inputs and are never SHAP drivers: healthy plate,
muscle strengthening, sleep, stress, less sitting and fish. Which ones apply depends on the plan's exercise
limits and diet (rules in config/action_plan_rules.yaml, `lifestyle`).
"""

from typing import Any

from app.services.action_plan_constraints import rules
from app.services.action_plan_factors import RiskFactor

TOPICS: dict[str, RiskFactor] = {
    "healthy_plate": RiskFactor(
        "healthy_plate",
        "Healthy plate",
        "Everyday healthy eating: the Malaysian Suku-Suku Separuh (#QuarterQuarterHalf) plate.",
        "Malaysian healthy plate quarter quarter half: vegetables and fruit, whole grains, protein, plain water",
    ),
    "strength": RiskFactor(
        "strength",
        "Muscle strength",
        "Muscle-strengthening activity, alongside aerobic activity.",
        "strength training muscle strengthening physical activity recommendations",
    ),
    "sleep": RiskFactor(
        "sleep",
        "Sleep",
        "Regular sleep of a healthy length; sleep apnoea is worth checking if you snore and feel sleepy in the day.",
        "sleep duration and sleep disorders obstructive sleep apnoea cardiovascular risk",
    ),
    "stress": RiskFactor(
        "stress",
        "Stress",
        "A simple daily way to manage stress.",
        "psychosocial stress depression and cardiovascular risk, stress management and relaxation",
    ),
    "sitting": RiskFactor(
        "sitting",
        "Less sitting",
        "Breaking up long periods of sitting and screen time.",
        "sedentary lifestyle sitting time screen time and cardiovascular disease",
    ),
    "fish": RiskFactor(
        "fish",
        "Fish",
        "Eating fish regularly as part of a heart-healthy diet.",
        "fish servings per week omega-3 and coronary heart disease",
    ),
}


def lifestyle_topics(
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None = None,
    constraints: Any = None,
) -> list[RiskFactor]:
    """Topics that fit this user, in the rules file's order."""
    config = rules()["lifestyle"]
    exercise = getattr(constraints, "exercise", None)
    exercise_allowed = getattr(exercise, "allowed", True)
    restricted = bool(getattr(exercise, "restricted", False))
    diets = (preferences or {}).get("diets") or []
    excluded = set(getattr(getattr(constraints, "doctor", None), "topics_exclude", None) or [])

    topics = []
    for key in config["order"]:
        if key in excluded:
            continue  # the doctor asked to leave it out
        if key in ("strength", "sitting") and not exercise_allowed:
            continue
        if key == "strength" and (restricted or _bp_at_or_above(assessment_input, config["strength"])):
            continue  # strength training: not with restricted exercise or uncontrolled blood pressure
        if key == "strength" and config["strength"]["not_if_inactive"] and assessment_input.get("activity_level") == "low":
            continue  # the guideline asks for some weeks of regular activity first
        if key == "fish" and "vegetarian" in diets:
            continue
        topics.append(TOPICS[key])
    return topics


def _bp_at_or_above(assessment_input: dict[str, Any], rule: dict[str, Any]) -> bool:
    def number(value: Any) -> float | None:
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    systolic, diastolic = number(assessment_input.get("systolic_bp")), number(assessment_input.get("diastolic_bp"))
    return (systolic is not None and systolic >= rule["not_if_systolic_at_or_above"]) or (
        diastolic is not None and diastolic >= rule["not_if_diastolic_at_or_above"]
    )
