"""Deterministic limits for an action plan, decided by rules before the AI runs.

The AI only personalises inside these limits (they are passed in the prompt), and action_plan_quality checks
every item against them. All numbers come from config/action_plan_rules.yaml, each with its source.

Precedence (docs/action-plan-clinician-review.md): acute safety rules (blood pressure at or above 180/110, a "yes"
safety answer the doctor has not seen) > the doctor's standing instructions > rules and the patient's answers.
Standing instructions never loosen the checks on AI text.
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
    # very_high_blood_pressure | warning_sign | screening_answer | doctor_instruction | high_estimated_risk
    restricted_reason: str | None = None
    weekly_target_minutes: int
    # False -> no exercise actions at all (very high blood pressure). Older plans have no field: treat as True.
    allowed: bool = True
    # Screening questions answered "yes" that the doctor has not acknowledged (keys from rules
    # screening.questions). These restrict activity and show the see-a-doctor banner.
    screening_flags: list[str] = []


class DietConstraints(BaseModel):
    # Diet preferences (halal, vegetarian): checked in diet items.
    forbidden_terms: list[str]
    focus: list[str]
    # From the doctor (clinical diet tags + foods to avoid): checked in every item, whatever its pillar.
    clinical_forbidden_terms: list[str] = []


class HabitsConstraints(BaseModel):
    # Requirement names, e.g. "home_bp_check"; required_factor_keys are the factors that satisfy them.
    required: list[str]
    required_factor_keys: list[str]


class BarrierTechnique(BaseModel):
    """A behaviour change technique for a barrier (number and name from the BCT Taxonomy v1)."""

    bct: str
    name: str
    hint: str


class BarrierTactic(BaseModel):
    barrier: str
    tactic: str
    keywords: list[str]
    # V2 (ACTION_PLAN_V2_ENABLED): the shorter sentence used when the tactic is added to a card.
    short_tactic: str = ""
    # Behaviour change techniques for this barrier, and the pillars they fit best (in order). Used by the planner
    # (action_plan_planner); left out of the legacy prompt (PROMPT_EXCLUDE).
    techniques: list[BarrierTechnique] = []
    best_pillars: list[Literal["exercise", "diet", "habits"]] = []


class DoctorConstraints(BaseModel):
    """How the patient's standing instructions shaped this plan (None on plans made without any)."""

    exercise_clearance: Literal["moderate", "light", "none"] | None = None
    # The clearance was set aside by an acute safety rule (see review_flags).
    clearance_suspended: bool = False
    # Why the plan needs the doctor's review: very_high_blood_pressure | new_safety_answer.
    review_flags: list[str] = []
    acknowledged_safety_flags: list[str] = []
    clinical_diet_tags: list[str] = []
    # Factors/topics the plan must include (only those that apply to this patient) or leave out.
    topics_include: list[str] = []
    topics_exclude: list[str] = []
    follow_up_timing: str | None = None
    # The doctor's own caps (the plan uses the lower of these and the patient's answers).
    max_minutes: int | None = None
    max_sessions: int | None = None
    # The lines of `why` that come from the doctor, so the app can show them under "From your doctor".
    # Not sent to the AI (it reads the structured fields above).
    why: list[str] = []


# Fields of PlanConstraints for the app only, left out of the AI's context.
PROMPT_EXCLUDE: dict[str, Any] = {
    "why": True,
    "doctor": {"why", "max_minutes", "max_sessions"},
    # Planner inputs (B3): not part of the legacy prompt, so its requests stay exactly as they were.
    "barriers": {"__all__": {"techniques", "best_pillars", "short_tactic"}},
}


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
    doctor: DoctorConstraints | None = None


def with_check_in_history(preferences: dict[str, Any] | None, assessment_input: dict[str, Any]) -> dict[str, Any] | None:
    """The plan's answers with earlier heart disease or a stroke taken from the check-in, which already asks. The check-in decides
    whatever the plan's form sent; older check-ins do not say, and then the form's answer stays."""
    answers = [assessment_input.get("earlier_heart_disease"), assessment_input.get("earlier_stroke")]
    known = True if "yes" in answers else False if answers == ["no", "no"] else None
    screening = (preferences or {}).get("screening")
    if known is None or (screening is None and not known):
        return preferences
    return {**(preferences or {}), "screening": {**(screening or {}), "heart_disease_or_stroke": known}}


def build_constraints(
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    flagged_keys: list[str],
    preferences: dict[str, Any] | None,
    directive: Any = None,
) -> PlanConstraints:
    """Limits for one plan. `directive` is the patient's CareDirective (action_plan_directives), or None."""
    preferences = preferences or {}
    config = rules()
    exercise_rules = config["exercise"]
    readiness = preferences.get("readiness") or "somewhat_ready"
    time_per_day = preferences.get("time_per_day") or "15-20"
    excluded = set(getattr(directive, "topics_exclude", None) or [])
    flagged_keys = [key for key in flagged_keys if key not in excluded]

    screening = preferences.get("screening") or {}
    answered_yes = [key for key in exercise_rules["screening"]["questions"] if screening.get(key)]
    acknowledged = list(getattr(directive, "acknowledged_safety_flags", None) or [])
    # Only answers the doctor has not seen restrict activity once a doctor has given instructions.
    screening_flags = [key for key in answered_yes if key not in acknowledged]
    very_high_bp = _very_high_bp(assessment_input, exercise_rules["no_exercise"])
    clearance = getattr(directive, "exercise_clearance", None)
    allowed, restricted, restricted_reason = _exercise_status(
        assessment, very_high_bp, screening_flags, clearance, exercise_rules["restricted"], exercise_rules["screening"]["stop_exercise"]
    )

    intensity: Intensity = "light" if restricted else exercise_rules["intensity_by_readiness"].get(readiness, "moderate")
    max_sessions = exercise_rules["max_sessions_per_week"].get(readiness, 5)
    max_minutes = exercise_rules["max_minutes_per_session"].get(time_per_day, 20)
    # The doctor's numbers are ceilings: never more than the patient said they can do.
    if getattr(directive, "max_sessions", None):
        max_sessions = min(max_sessions, directive.max_sessions)
    if getattr(directive, "max_minutes", None):
        max_minutes = min(max_minutes, directive.max_minutes)

    diets = preferences.get("diets") or []
    forbidden = [term for diet in diets for term in config["diet"]["forbidden_terms"].get(diet, [])]
    focus = [config["diet"]["focus_by_factor"][key] for key in flagged_keys if key in config["diet"]["focus_by_factor"]]
    tag_rules = config["clinical_diet_tags"]
    tags = [tag for tag in getattr(directive, "clinical_diet_tags", None) or [] if isinstance(tag_rules.get(tag), dict)]
    clinical_terms = [term for tag in tags for term in tag_rules[tag].get("terms", [])]
    clinical_terms += list(getattr(directive, "foods_to_avoid", None) or [])
    focus += [tag_rules[tag]["focus"] for tag in tags if tag_rules[tag].get("focus")]
    focus += list(getattr(directive, "diet_focus", None) or [])

    required_by_factor = config["habits"]["required"]
    required_keys = [key for key in flagged_keys if key in required_by_factor]
    if restricted_reason == "very_high_blood_pressure":
        required_keys.insert(0, "bp_urgent")  # see a doctor soon; no exercise, so no activity question either
    elif restricted_reason == "warning_sign" or (restricted and restricted_reason != "doctor_instruction" and allowed):
        required_keys.append("activity_safety")  # not when the doctor already decided the activity level

    description = exercise_rules["intensity_descriptions"][intensity]
    why = _why(
        config, allowed, restricted, restricted_reason, screening_flags, max_minutes, max_sessions, description, diets
    )

    doctor: DoctorConstraints | None = None
    if directive is not None:
        doctor, doctor_why = _doctor_constraints(config, directive, clearance, very_high_bp, screening_flags, tags)
        why = doctor_why + why

    plan_rules = config["plan"]
    barrier_rules = config["barriers"]
    barriers = [
        BarrierTactic(
            barrier=key,
            tactic=barrier_rules[key]["tactic"],
            keywords=list(barrier_rules[key]["keywords"]),
            short_tactic=barrier_rules[key].get("short_tactic") or "",
            techniques=[BarrierTechnique(**technique) for technique in barrier_rules[key].get("techniques") or []],
            best_pillars=list(barrier_rules[key].get("best_pillars") or []),
        )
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
        diet=DietConstraints(
            forbidden_terms=list(dict.fromkeys(forbidden)),
            focus=list(dict.fromkeys(focus)),
            clinical_forbidden_terms=list(dict.fromkeys(clinical_terms)),
        ),
        habits=HabitsConstraints(
            required=[required_by_factor[key] for key in dict.fromkeys(required_keys)],
            required_factor_keys=list(dict.fromkeys(required_keys)),
        ),
        max_items=plan_rules["max_items"],
        items_per_pillar=plan_rules["start_small_items_per_pillar"] if readiness == "start_small" else plan_rules["items_per_pillar_min"],
        barriers=barriers,
        why=why,
        doctor=doctor,
    )


def _exercise_status(
    assessment: dict[str, Any],
    very_high_bp: bool,
    screening_flags: list[str],
    clearance: str | None,
    rule: dict[str, Any],
    stops: list[str],
) -> tuple[bool, bool, str | None]:
    """(allowed, restricted, reason), most serious reason first.

    1. Very high blood pressure: no exercise, whatever the doctor set before.
    2. The doctor said no exercise.
    3. A warning sign the doctor has not seen (chest pain, fainting, breathlessness, told to avoid exercise): no exercise.
    4. Another "yes" safety answer the doctor has not seen: light only. Both suspend a doctor's clearance.
    5. The doctor said light, or cleared moderate activity (which lifts the high-estimate rule).
    6. Rules: light only at a high estimated risk.
    """
    if very_high_bp:
        return False, True, "very_high_blood_pressure"
    if clearance == "none":
        return False, True, "doctor_instruction"
    if any(key in stops for key in screening_flags):
        return False, True, "warning_sign"
    if screening_flags:
        return True, True, "screening_answer"
    if clearance == "light":
        return True, True, "doctor_instruction"
    if clearance == "moderate":
        return True, False, None
    if assessment.get("risk_category") in rule["risk_categories"]:
        return True, True, "high_estimated_risk"
    return True, False, None


def _why(
    config: dict[str, Any],
    allowed: bool,
    restricted: bool,
    reason: str | None,
    screening_flags: list[str],
    max_minutes: int,
    max_sessions: int,
    description: str,
    diets: list[str],
) -> list[str]:
    exercise_rules = config["exercise"]
    why = [
        f"Exercise starts small: up to {max_minutes} minutes, on up to {max_sessions} days, to fit your time and pace.",
        f"Intensity: {description}.",
    ]
    if reason == "very_high_blood_pressure":
        why = [exercise_rules["no_exercise_description"]]
    elif reason == "warning_sign":
        why = [exercise_rules["stop_description"]]
    elif not allowed:
        why = []  # the doctor said no exercise; the doctor's line says so
    elif restricted and reason != "doctor_instruction":
        why.insert(0, exercise_rules["screening_description" if screening_flags else "restricted_description"])
    if diets:
        why.append(f"Food ideas follow your {' and '.join(diets)} preference.")
    return why


def _doctor_constraints(
    config: dict[str, Any],
    directive: Any,
    clearance: str | None,
    very_high_bp: bool,
    screening_flags: list[str],
    tags: list[str],
) -> tuple[DoctorConstraints, list[str]]:
    texts = config["directives"]
    review_flags = []
    if very_high_bp:
        review_flags.append("very_high_blood_pressure")
    if screening_flags:
        review_flags.append("new_safety_answer")
    # A clearance is set aside by an acute rule: the doctor gave it without knowing about this reading or answer.
    suspended = clearance in ("moderate", "light") and (very_high_bp or bool(screening_flags))

    why: list[str] = []
    if suspended:
        stops = any(key in config["exercise"]["screening"]["stop_exercise"] for key in screening_flags)
        why.append(texts["suspended_descriptions"]["very_high_blood_pressure" if very_high_bp else "warning_sign" if stops else "new_safety_answer"])
    elif clearance:
        why.append(texts["clearance_descriptions"][clearance])
    why += [config["clinical_diet_tags"][tag]["why"] for tag in tags]
    if directive.foods_to_avoid:
        why.append(f"Your doctor asked you to avoid: {', '.join(directive.foods_to_avoid)}.")
    if directive.max_minutes or directive.max_sessions:
        caps = [f"{directive.max_minutes} minutes a session" if directive.max_minutes else "",
                f"{directive.max_sessions} days a week" if directive.max_sessions else ""]
        why.append(f"Your doctor set an exercise limit of up to {' and '.join(cap for cap in caps if cap)}.")
    timing = directive.follow_up_timing
    if timing and not very_high_bp:
        why.append(f"Your doctor asked to see you {timing}.")

    return DoctorConstraints(
        exercise_clearance=clearance,
        clearance_suspended=suspended,
        review_flags=review_flags,
        acknowledged_safety_flags=list(directive.acknowledged_safety_flags),
        clinical_diet_tags=tags,
        topics_include=[key for key in directive.topics_include if key not in directive.topics_exclude],
        topics_exclude=list(directive.topics_exclude),
        follow_up_timing=timing,
        max_minutes=directive.max_minutes,
        max_sessions=directive.max_sessions,
        why=why,
    ), why


def _very_high_bp(assessment_input: dict[str, Any], rule: dict[str, Any]) -> bool:
    systolic = _number(assessment_input.get("systolic_bp"))
    diastolic = _number(assessment_input.get("diastolic_bp"))
    return (systolic is not None and systolic >= rule["systolic_at_or_above"]) or (
        diastolic is not None and diastolic >= rule["diastolic_at_or_above"]
    )


def _number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None
