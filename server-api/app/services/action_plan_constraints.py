"""Deterministic limits for an action plan, decided by rules before the AI runs.

The AI only personalises inside these limits (they are passed in the prompt), and action_plan_quality checks
every item against them. All numbers come from config/action_plan_rules.yaml, each with its source.
"""

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel

RULES_PATH = Path(__file__).resolve().parent.parent / "config" / "action_plan_rules.yaml"

Intensity = Literal["light", "light_to_moderate", "moderate"]


@lru_cache(maxsize=1)
def rules() -> dict[str, Any]:
    with RULES_PATH.open(encoding="utf-8") as file:
        return yaml.safe_load(file)


class ExerciseConstraints(BaseModel):
    max_sessions_per_week: int
    max_minutes_per_session: int
    intensity: Intensity
    intensity_description: str
    # Light activity only (high estimated risk, a "yes" screening answer, or no exercise at all).
    restricted: bool
    # high_estimated_risk | screening_answer | very_high_blood_pressure
    restricted_reason: str | None = None
    weekly_target_minutes: int
    # False -> no exercise actions at all (very high blood pressure). Older plans have no field: treat as True.
    allowed: bool = True
    # Screening questions answered "yes" (keys from rules screening.questions).
    screening_flags: list[str] = []


class DietConstraints(BaseModel):
    forbidden_terms: list[str]
    focus: list[str]


class HabitsConstraints(BaseModel):
    # Requirement names, e.g. "home_bp_check"; required_factor_keys are the factors that satisfy them.
    required: list[str]
    required_factor_keys: list[str]


class BarrierTactic(BaseModel):
    barrier: str
    tactic: str
    keywords: list[str]


class PlanConstraints(BaseModel):
    exercise: ExerciseConstraints
    diet: DietConstraints
    habits: HabitsConstraints
    max_items: int
    items_per_pillar: int
    # One tactic per barrier the user picked; each must be covered by at least one action.
    barriers: list[BarrierTactic] = []
    # Plain-language reasons for the limits, shown under "Why these limits?".
    why: list[str]


def build_constraints(
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    flagged_keys: list[str],
    preferences: dict[str, Any] | None,
) -> PlanConstraints:
    preferences = preferences or {}
    config = rules()
    exercise_rules = config["exercise"]
    readiness = preferences.get("readiness") or "somewhat_ready"
    time_per_day = preferences.get("time_per_day") or "15-20"

    screening = preferences.get("screening") or {}
    screening_flags = [key for key in exercise_rules["screening"]["questions"] if screening.get(key)]
    allowed = not _very_high_bp(assessment_input, exercise_rules["no_exercise"])
    restricted, restricted_reason = _restricted(assessment, allowed, screening_flags, exercise_rules["restricted"])
    intensity: Intensity = "light" if restricted else exercise_rules["intensity_by_readiness"].get(readiness, "moderate")
    max_sessions = exercise_rules["max_sessions_per_week"].get(readiness, 5)
    max_minutes = exercise_rules["max_minutes_per_session"].get(time_per_day, 20)

    diets = preferences.get("diets") or []
    forbidden = [term for diet in diets for term in config["diet"]["forbidden_terms"].get(diet, [])]
    focus = [config["diet"]["focus_by_factor"][key] for key in flagged_keys if key in config["diet"]["focus_by_factor"]]

    required_by_factor = config["habits"]["required"]
    required_keys = [key for key in flagged_keys if key in required_by_factor]
    if preferences.get("takes_prescribed_medicine"):
        required_keys.append("medicine_adherence")
    if not allowed:
        required_keys.insert(0, "bp_urgent")  # see a doctor soon; no exercise, so no activity question either
    elif restricted:
        required_keys.append("activity_safety")

    description = exercise_rules["intensity_descriptions"][intensity]
    why = [
        f"Exercise starts small: up to {max_minutes} minutes, on up to {max_sessions} days, to fit your time and pace.",
        f"Intensity: {description}.",
    ]
    if not allowed:
        why = [exercise_rules["no_exercise_description"]]
    elif restricted:
        why.insert(0, exercise_rules["screening_description" if screening_flags else "restricted_description"])
    if diets:
        why.append(f"Food ideas follow your {' and '.join(diets)} preference.")

    plan_rules = config["plan"]
    barrier_rules = config["barriers"]
    barriers = [
        BarrierTactic(barrier=key, tactic=barrier_rules[key]["tactic"], keywords=list(barrier_rules[key]["keywords"]))
        for key in dict.fromkeys(preferences.get("main_barriers") or [])
        if key in barrier_rules and isinstance(barrier_rules[key], dict)
    ]
    return PlanConstraints(
        exercise=ExerciseConstraints(
            max_sessions_per_week=max_sessions,
            max_minutes_per_session=max_minutes,
            intensity=intensity,
            intensity_description=description,
            restricted=restricted,
            restricted_reason=restricted_reason,
            weekly_target_minutes=exercise_rules["weekly_target_minutes"],
            allowed=allowed,
            screening_flags=screening_flags,
        ),
        diet=DietConstraints(forbidden_terms=list(dict.fromkeys(forbidden)), focus=list(dict.fromkeys(focus))),
        habits=HabitsConstraints(
            required=[required_by_factor[key] for key in dict.fromkeys(required_keys)],
            required_factor_keys=list(dict.fromkeys(required_keys)),
        ),
        max_items=plan_rules["max_items"],
        items_per_pillar=plan_rules["start_small_items_per_pillar"] if readiness == "start_small" else plan_rules["items_per_pillar_min"],
        barriers=barriers,
        why=why,
    )


def _very_high_bp(assessment_input: dict[str, Any], rule: dict[str, Any]) -> bool:
    systolic = _number(assessment_input.get("systolic_bp"))
    diastolic = _number(assessment_input.get("diastolic_bp"))
    return (systolic is not None and systolic >= rule["systolic_at_or_above"]) or (
        diastolic is not None and diastolic >= rule["diastolic_at_or_above"]
    )


def _restricted(assessment: dict[str, Any], allowed: bool, screening_flags: list[str], rule: dict[str, Any]) -> tuple[bool, str | None]:
    """Most serious reason first: no exercise at all, then a screening answer, then a high estimate."""
    if not allowed:
        return True, "very_high_blood_pressure"
    if screening_flags:
        return True, "screening_answer"
    if assessment.get("risk_category") in rule["risk_categories"]:
        return True, "high_estimated_risk"
    return False, None


def _number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None
