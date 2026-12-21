"""Every vetted template variant the rule-based path can render, for the 3b checks (word limits, evidence,
number inventory). Fictional patients only; no AI, network or database.

`rendered()` yields (label, item) for:
- every (factor or topic, pillar) template and the fixed items, built directly for each grid patient;
- every composed template plan (compose_template_items), so barrier tactics and checklist phrases are included;
- the one-card urgent review plan.
"""

import itertools
from collections.abc import Iterator
from typing import Any

from app.services import action_plan_fallback_service as fallback
from app.services.action_plan_constraints import build_constraints
from app.services.action_plan_directives import CareDirective
from app.services.action_plan_factors import ordered_factors
from app.services.action_plan_lifestyle import TOPICS
from app.services.action_plan_pillars import PILLARS, allowed_pillars

BASE = {"smoking_status": "no", "activity_level": "high", "weight": 62, "height_cm": 168, "systolic_bp": 118, "diastolic_bp": 76}
PATIENTS: dict[str, tuple[str, dict[str, Any]]] = {
    "low": ("low", BASE),
    "moderate": ("moderate", {**BASE, "systolic_bp": 145, "diastolic_bp": 92, "smoking_status": "yes", "weight": 92, "height_cm": 170}),
    "high": ("high", {**BASE, "systolic_bp": 150, "diastolic_bp": 95, "smoking_status": "yes", "activity_level": "low", "weight": 95,
                      "cholesterol_category": "above_normal", "glucose_category": "above_normal", "alcohol_intake": "yes"}),
    "stage2": ("moderate", {**BASE, "systolic_bp": 165, "diastolic_bp": 102, "total_cholesterol": 240}),
    "very_high_bp": ("moderate", {**BASE, "systolic_bp": 186, "diastolic_bp": 112, "smoking_status": "yes"}),
    "same_visit_bp": ("high", {**BASE, "systolic_bp": 212, "diastolic_bp": 124}),
    "categories_only": ("moderate", {"smoking_status": "yes", "activity_level": "low", "weight_category": "obese",
                                     "bp_category": "high", "cholesterol_category": "well_above_normal"}),
    "missing": ("moderate", {"smoking_status": "yes", "activity_level": "low"}),
    "elevated": ("moderate", {**BASE, "systolic_bp": 132, "diastolic_bp": 86, "smoking_status": "yes"}),
    "high_no_reading": ("high", {"smoking_status": "yes", "activity_level": "low", "weight": 88, "height_cm": 165}),
    "diagnosed": ("moderate", {**BASE, "diagnosed_hypertension": "yes", "diabetes_history": "yes", "glucose_category": "well_above_normal"}),
}
PREFERENCES = [
    {"readiness": readiness, "time_per_day": time, "main_barriers": barriers, "diets": diets}
    for readiness, time, barriers, diets in itertools.product(
        ["start_small", "somewhat_ready", "very_ready"],
        ["5-10", "15-20", "30+"],
        [["busy"], ["cost", "forgetful"], ["busy", "low_energy", "cost", "forgetful", "motivation"]],
        [[], ["halal", "vegetarian"]],
    )
]
DIRECTIVES = [
    None,
    CareDirective(exercise_clearance="none"),
    CareDirective(exercise_clearance="light", max_minutes=5, max_sessions=2),
    CareDirective(clinical_diet_tags=["high_potassium"], foods_to_avoid=["kicap", "teh tarik"]),
]


def _assessment(risk: str) -> dict[str, Any]:
    return {"assessment_id": "grid", "risk_score": {"low": 0.08, "moderate": 0.15, "high": 0.28}[risk], "risk_category": risk,
            "confidence_level": "high", "missing_inputs": [], "explanation": None}


def scenarios() -> Iterator[tuple[str, dict[str, Any], dict[str, Any], dict[str, Any], Any]]:
    for (name, (risk, inputs)), prefs, directive in itertools.product(PATIENTS.items(), PREFERENCES, DIRECTIVES):
        assessment = _assessment(risk)
        if name == "missing":
            assessment["missing_inputs"] = ["systolic_bp", "total_cholesterol", "weight"]
        flagged = [factor.key for factor in ordered_factors(assessment, inputs)]
        limits = build_constraints(assessment, inputs, flagged, prefs, directive)
        yield f"{name}/{prefs['readiness']}/{prefs['time_per_day']}/{len(prefs['main_barriers'])}b/{directive!r:.30}", \
            assessment, inputs, prefs, limits


def template_keys() -> list[tuple[str, str]]:
    keys = [(key, pillar) for key, _ in fallback.TEMPLATES for pillar in [_]]
    keys += [(topic, pillar) for topic in TOPICS for pillar in allowed_pillars(topic)]
    keys += [("activity_safety", "habits"), ("bp_urgent", "habits")]
    keys += [("general", pillar) for pillar in PILLARS]
    return list(dict.fromkeys(keys))


def rendered() -> Iterator[tuple[str, dict[str, Any], dict[str, Any], dict[str, Any], Any]]:
    """(label, item, inputs, assessment, limits) for every rendered template variant."""
    seen: set[str] = set()
    for label, assessment, inputs, prefs, limits in scenarios():
        items = [fallback.fallback_item_for(key, pillar, assessment, inputs, prefs, limits) for key, pillar in template_keys()]
        items += [fallback.last_resort_item(pillar, prefs, limits) for pillar in PILLARS]
        items += fallback.compose_template_items(assessment, inputs, prefs, limits)
        items += fallback.urgent_review_plan(inputs)["items"]
        for item in items:
            fingerprint = repr(sorted((key, repr(value)) for key, value in item.items()))
            if fingerprint not in seen:
                seen.add(fingerprint)
                yield label, item, inputs, assessment, limits
