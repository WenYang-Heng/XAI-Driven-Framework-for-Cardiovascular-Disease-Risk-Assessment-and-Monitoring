"""Rule-based action plan, used when the AI generator is unavailable or an AI item fails the safety check.

Templates are keyed by (factor, pillar): a factor with two pillars has one template for each (blood pressure ->
a lower-salt diet item and a home BP monitoring habit; weight -> an exercise item and a diet item). Each pillar
also has a prevention template, used when no flagged factor fills it.

Targets and routines come from the lifestyle chapter of the Malaysian Hypertension CPG 2018 (pages cited on each
item). Items with no supporting passage in the indexed guideline carry no citation. Diet examples come from the
Malaysian food-swap list (filtered by the user's diets).
"""

import re
from collections.abc import Callable
from typing import Any

from app.models import ActionPlanPayload
from app.services.action_plan_constraints import rules
from app.services.action_plan_factors import (
    DOCTOR_FOLLOW_UP_KEY,
    RiskFactor,
    bp_follow_up,
    bp_reading,
    ordered_factors,
    without_excluded,
)
from app.services.action_plan_goals import spread_days
from app.services.action_plan_lifestyle import TOPICS, lifestyle_topics
from app.services.action_plan_pillars import PILLARS, Pillar, allowed_pillars, compose_plan
from app.services.food_swaps import swap_examples

HYPERTENSION_CPG = "Malaysian Hypertension CPG 2018"
CVD_PREVENTION_CPG = "Malaysian CVD Prevention CPG 2017"


def _cite(page: int, section: str, source: str = HYPERTENSION_CPG) -> dict[str, Any]:
    return {"source_name": source, "page": page, "section": section}


HOME_BP_SOURCE = _cite(32, "2.2 Home BP Measurement (HBPM) Using Electronic Devices")
FOLLOW_UP_SOURCE = _cite(38, "Table 3-E Recommended Follow-Up Based on Initial Blood Pressure")
HEALTHY_LIVING_SOURCE = _cite(41, "4.9 Healthy living recommendations")
HEALTHY_EATING_SOURCE = _cite(40, "4.5 Healthy Eating")
POTASSIUM_SOURCE = _cite(41, "4.8 Dietary Potassium Intake")
ACTIVITY_SOURCE = _cite(40, "4.4 Regular Physical Activity")
WEIGHT_SOURCE = _cite(39, "4.1 Weight Reduction")
ALCOHOL_SOURCE = _cite(40, "4.3 Alcohol Consumption")
SMOKING_SOURCE = _cite(40, "4.6 Cessation of Smoking")
RELAXATION_SOURCE = _cite(40, "4.7 Relaxation Therapy")
PLATE_SOURCE = _cite(69, "8.1.3.5 Malaysian Healthy Eating Recommendations - #QuarterQuarterHalf", CVD_PREVENTION_CPG)
WHOLE_GRAIN_SOURCE = _cite(62, "8.1.2.1 Whole Grains and Dietary Fibre", CVD_PREVENTION_CPG)
FISH_SOURCE = _cite(65, "8.1.2.6 Fish", CVD_PREVENTION_CPG)
STRENGTH_SOURCE = _cite(73, "8.2 Physical activity", CVD_PREVENTION_CPG)
STRENGTH_FREQUENCY_SOURCE = _cite(80, "8.4.1.1 Non-pharmacological Interventions", CVD_PREVENTION_CPG)
INACTIVITY_SOURCE = _cite(37, "5.2.3 Physical Inactivity", CVD_PREVENTION_CPG)
SLEEP_SOURCE = _cite(45, "6.5 Sleep Disorders", CVD_PREVENTION_CPG)
STRESS_SOURCE = _cite(47, "6.6 Psychosocial Factors/ Depression", CVD_PREVENTION_CPG)
ADHERENCE_SOURCE = _cite(112, "10.1 Prevalence (adherence)", CVD_PREVENTION_CPG)
SUGAR_SOURCE = _cite(62, "8.1.2.2 Sugar", CVD_PREVENTION_CPG)
RISK_ASSESSMENT_SOURCE = _cite(28, "3.1 Primary Prevention", CVD_PREVENTION_CPG)
REGULAR_REVIEW_SOURCE = _cite(30, "3.1 Primary Prevention", CVD_PREVENTION_CPG)

MEDICINE_TEMPLATE_ID = "medicine_adherence"

DISCLAIMER = (
    "This plan supports health awareness and self-management. It is based on a screening estimate, "
    "not a diagnosis, and does not replace medical advice or prescribed treatment."
)

MWF = ["monday", "wednesday", "friday"]
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday"]

# Goal per template: (target, sessions per week, suggested days). The user can step it up later.
GOALS: dict[str, tuple[str, int, list[str]]] = {
    "high_risk:habits": ("Book and attend a check-up", 1, []),
    "blood_pressure:diet": ("1 lower-salt meal", 3, MWF),
    "blood_pressure:habits": ("2 home BP readings", 2, ["monday", "thursday"]),
    "smoking:habits": ("Delay a cigarette by 10 minutes", 5, WEEKDAYS),
    "cholesterol:diet": ("1 fibre-rich meal", 3, MWF),
    "glucose:diet": ("Swap 1 sweet drink for water", 5, WEEKDAYS),
    "activity:exercise": ("10-minute brisk walk", 3, MWF),
    "weight:exercise": ("10-minute walk after a meal", 3, MWF),
    "weight:diet": ("Half-plate vegetables at dinner", 3, MWF),
    "alcohol:habits": ("Alcohol-free day", 2, ["tuesday", "thursday"]),
    "missing_inputs:habits": ("Get one missing health value", 1, []),
    "activity_safety:habits": ("Ask your doctor about safe activity", 1, []),
    "bp_urgent:habits": ("See a doctor about your blood pressure", 1, []),
    "medicine_adherence:habits": ("Take medicines as prescribed", 7, ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]),
    "general:exercise": ("10-minute walk after dinner", 3, MWF),
    "general:diet": ("1 extra serving of vegetables", 3, MWF),
    "general:habits": ("Home BP check", 1, ["saturday"]),
}

def generate_fallback_plan(
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None = None,
    constraints: Any = None,
) -> ActionPlanPayload:
    preferences = preferences or {}
    risk_category = assessment.get("risk_category") or "moderate"
    factors = without_excluded(ordered_factors(assessment, assessment_input), constraints)

    # Flagged factors first, then everyday topics that fit the plan (they fill any remaining room).
    topics = [*factors, *lifestyle_topics(assessment_input, preferences, constraints)]
    rank = {factor.key: index for index, factor in enumerate(topics)}
    candidates = [
        template
        for factor in topics
        for pillar in allowed_pillars(factor.key)
        if (template := template_for(factor, pillar, assessment_input, preferences, constraints))
    ]
    items = compose_plan(
        candidates,
        rank,
        start_small=preferences.get("readiness") == "start_small",
        top_up=lambda pillar: fallback_item_for("general", pillar, assessment, assessment_input, preferences, constraints),
        closed_pillars={"exercise"} if constraints is not None and not constraints.exercise.allowed else set(),
    )
    cover_barriers(items, constraints)

    return ActionPlanPayload(
        title=f"{risk_category.title()} Risk Action Plan",
        summary=_summary(items),
        items=items,
        disclaimer=DISCLAIMER,
    )


def fallback_item_for(
    factor_key: str,
    pillar: Pillar,
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None = None,
    constraints: Any = None,
) -> dict[str, Any]:
    """A vetted template for one factor in one pillar, or that pillar's prevention template.

    Used to replace an unsafe AI item, to fill a pillar the AI left empty, and for required habits.
    """
    preferences = preferences or {}
    if factor_key == "activity_safety":
        return _finish(_activity_safety_item(), "activity_safety:habits", "activity_safety", "habits", preferences, constraints)
    if factor_key == "bp_urgent":
        return _finish(_bp_urgent_item(assessment_input), "bp_urgent:habits", "bp_urgent", "habits", preferences, constraints)
    if factor_key == MEDICINE_TEMPLATE_ID:
        return _finish(_medicine_item(), "medicine_adherence:habits", MEDICINE_TEMPLATE_ID, "habits", preferences, constraints)
    if factor_key in TOPICS and pillar in allowed_pillars(factor_key):
        template = template_for(TOPICS[factor_key], pillar, assessment_input, preferences, constraints)
        if template:
            return template
    factor = next((factor for factor in ordered_factors(assessment, assessment_input) if factor.key == factor_key), None)
    if factor and pillar in allowed_pillars(factor.key):
        template = template_for(factor, pillar, assessment_input, preferences, constraints)
        if template:
            return template
    return _prevention_item(pillar, preferences, constraints)


def template_for(
    factor: RiskFactor,
    pillar: Pillar,
    assessment_input: dict[str, Any],
    preferences: dict[str, Any],
    constraints: Any = None,
) -> dict[str, Any] | None:
    builder = TEMPLATES.get((factor.key, pillar))
    if not builder:
        return None
    item = builder(factor, assessment_input, preferences)
    return _finish(item, f"{factor.key}:{pillar}", factor.key, pillar, preferences, constraints)


def _finish(
    item: dict[str, Any],
    goal_key: str,
    factor_key: str,
    pillar: Pillar,
    preferences: dict[str, Any],
    constraints: Any = None,
) -> dict[str, Any]:
    # Templates whose goal size comes from the rules file carry their own goal fields.
    target, sessions, days = GOALS.get(goal_key) or (item.pop("target"), item.pop("sessions_per_week"), item.pop("suggested_days"))
    # "Start small" keeps repeating habits to at most 3 sessions a week (medicines are always as prescribed).
    if preferences.get("readiness") == "start_small" and sessions > 3 and item.get("template_id") != MEDICINE_TEMPLATE_ID:
        sessions, days = 3, MWF
    finished = {
        **item,
        "source": "template",
        "factor_key": factor_key,
        "pillar": pillar,
        "target": target,
        "sessions_per_week": sessions,
        "suggested_days": list(days),
    }
    if pillar == "exercise" and constraints is not None:
        finished = _fit_exercise(finished, constraints.exercise)
    return finished


_MINUTES = re.compile(r"(\d+)(\s*-?\s*(?:minute|minutes|min)\b)(?!\s*(?:a|per|each|every)\s+week)", re.IGNORECASE)


def _fit_exercise(item: dict[str, Any], exercise: Any) -> dict[str, Any]:
    """Keep a vetted exercise template inside the plan's limits.

    Restricted -> replaced by a light, easy-walk version. Otherwise session minutes are clamped to the time cap
    and sessions to the readiness cap.
    """
    cap = exercise.max_minutes_per_session
    minutes = min(10, cap)
    if exercise.restricted:
        return {
            **item,
            "title": "Take easy short walks",
            "priority": "medium",
            "difficulty": "easy",
            "reason": (
                "Your doctor asked you to keep activity light for now. Easy walks keep you moving within that."
                if getattr(exercise, "restricted_reason", None) == "doctor_instruction"
                else "Light activity is a safe start while your blood pressure or overall estimate is high. Ask your doctor before doing more."
            ),
            "timeframe": "This week",
            "specific_examples": ["Easy walk after dinner", "Gentle stretching", "Walk along a corridor or around the house"],
            "next_step": f"Take three easy {minutes}-minute walks this week, at a pace where you can talk and sing.",
            "barrier_plan": "If you feel unwell, stop and rest, and tell your doctor.",
            "measure": "Easy walks this week",
            "target": f"{minutes}-minute easy walk",
            "sessions_per_week": min(3, exercise.max_sessions_per_week),
            "suggested_days": MWF[: min(3, exercise.max_sessions_per_week)],
        }

    def clamp(text: str) -> str:
        return _MINUTES.sub(lambda match: f"{min(int(match.group(1)), cap)}{match.group(2)}", text)

    fitted = {**item}
    for field in ("target", "next_step"):
        fitted[field] = clamp(str(fitted[field]))
    for field in ("specific_examples",):
        fitted[field] = [clamp(str(value)) for value in fitted[field]]
    if fitted["sessions_per_week"] > exercise.max_sessions_per_week:
        fitted["sessions_per_week"] = exercise.max_sessions_per_week
        fitted["suggested_days"] = fitted["suggested_days"][: exercise.max_sessions_per_week]
    return fitted


def cover_barriers(items: list[dict[str, Any]], constraints: Any) -> None:
    """Make sure every barrier the user picked is addressed by at least one action.

    An action counts when it is tagged with the barrier and its barrier plan contains the tactic. Barriers no
    action covers get the rules file's tactic sentence on the least-tagged actions in turn (in plan order).
    """
    tactics = list(getattr(constraints, "barriers", []) or [])
    if not items or not tactics:
        return

    def has_tactic(item: dict[str, Any], tactic: Any) -> bool:
        text = f"{item.get('barrier_plan') or ''} {item.get('next_step') or ''}".lower()
        return any(re.search(rf"(?<![\w-]){re.escape(keyword.lower())}(?![\w-])", text) for keyword in tactic.keywords)

    for item in items:
        if item.get("locked"):
            continue  # the doctor's text and tags stay as written
        claimed = [barrier for barrier in item.get("helps_with") or [] if any(t.barrier == barrier and has_tactic(item, t) for t in tactics)]
        item["helps_with"] = claimed
    uncovered = [tactic for tactic in tactics if not any(tactic.barrier in (item.get("helps_with") or []) for item in items)]
    order = sorted((index for index, item in enumerate(items) if not item.get("locked")), key=lambda index: (len(items[index]["helps_with"]), index))
    if not order:
        return
    for position, tactic in enumerate(uncovered):
        item = items[order[position % len(order)]]
        if not has_tactic(item, tactic):
            item["barrier_plan"] = f"{item.get('barrier_plan') or ''} {tactic.tactic}".strip()
        item["helps_with"] = [*item["helps_with"], tactic.barrier]


def _food_examples(factor_keys: list[str], preferences: dict[str, Any], fallback: list[str]) -> list[str]:
    """Malaysian food swaps for this factor and the user's diets, else the template's own examples."""
    return swap_examples(factor_keys, preferences.get("diets") or [], limit=4) or fallback


# ---------- Templates: (factor, pillar) -> item ----------


def _follow_up_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    timing = bp_follow_up(assessment_input)
    return {
        "title": "Arrange a check-up to review this result",
        "priority": "high",
        "factor": factor.label,
        "difficulty": "moderate",
        "reason": (
            "Your screening estimate is high. A healthcare provider can assess your overall cardiovascular risk "
            "properly and tell you which of these changes matter most for you."
        ),
        "timeframe": timing.capitalize() if timing else "Within the next 2 weeks",
        "specific_examples": [
            "Book at a klinik kesihatan or your usual GP",
            "Bring this assessment and recent results",
            "Write down 2-3 questions before the visit",
            "Ask which tests or readings to repeat",
        ],
        "next_step": "Book the appointment this week and save this assessment to show at the visit.",
        "barrier_plan": "If getting a slot is hard, ask about community clinics or a pharmacy health check first.",
        "measure": "Appointment booked and attended",
        # Table 3-E is cited only for the guideline's own timing, not one the doctor chose.
        "guideline_sources": (
            [FOLLOW_UP_SOURCE, REGULAR_REVIEW_SOURCE]
            if timing and assessment_input.get(DOCTOR_FOLLOW_UP_KEY) != timing
            else [REGULAR_REVIEW_SOURCE]
        ),
    }


def _salt_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    reading = bp_reading(assessment_input)
    reason = (f"Your reported reading was {reading}. " if reading else "Your blood pressure was reported as above normal. ") + (
        "The Malaysian hypertension guideline recommends less salt and more fruit, vegetables and legumes to help "
        "lower blood pressure."
    )
    return {
        "title": "Cut salt in your meals",
        "priority": "high",
        "factor": factor.label,
        "difficulty": "moderate",
        "reason": reason,
        "timeframe": "Next 7 days",
        "specific_examples": _food_examples(
            ["blood_pressure"],
            preferences,
            ["Ask for less kuah, gravy or sauce", "Taste before adding soy sauce or salt",
             "Swap one processed food for fresh food", "Add fruit, vegetables or ulam to meals"],
        ),
        "next_step": "Choose three meals this week to make lower in salt.",
        "barrier_plan": "Eating out? Ask for less kuah or sauce, or have it on the side.",
        "measure": "Lower-salt meals this week",
        "guideline_sources": [HEALTHY_LIVING_SOURCE, POTASSIUM_SOURCE],
    }


def _bp_monitoring_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    timing = bp_follow_up(assessment_input)
    from_doctor = bool(timing) and assessment_input.get(DOCTOR_FOLLOW_UP_KEY) == timing
    reason = "Home readings help confirm whether your blood pressure stays high."
    if from_doctor:
        reason += f" Your doctor asked for a blood pressure check {timing}."
    elif timing:
        reason += f" For your reading, the guideline suggests a check by a healthcare provider {timing}."
    return {
        "title": "Track your blood pressure at home",
        "priority": "high" if timing else "medium",
        "factor": factor.label,
        "difficulty": "easy",
        "reason": reason,
        "timeframe": timing.capitalize() if timing else "This month",
        "specific_examples": [
            "Sit quietly for a minute, back supported",
            "No smoking or caffeine 30 minutes before",
            "Take 2 readings, 1 minute apart",
            "Write the readings down",
        ],
        "next_step": (f"Book a BP check {timing} and log home readings to bring along." if timing
                      else "Take one reading this week and write it down."),
        "barrier_plan": (
            "No home monitor? Use the free BP machine at a pharmacy or clinic. Upper-arm devices are preferred; "
            "wrist and finger devices are not recommended."
        ),
        "measure": "BP readings logged",
        "guideline_sources": [HOME_BP_SOURCE] + ([FOLLOW_UP_SOURCE] if timing and not from_doctor else []),
    }


def _smoking_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": "Take a first step towards quitting smoking",
        "priority": "high",
        "factor": factor.label,
        "difficulty": "hard",
        "reason": (
            "Smoking raises blood pressure in the short term, and stopping is one of the most important ways to "
            "reduce overall cardiovascular risk."
        ),
        "timeframe": "Next 7 days",
        "specific_examples": [
            "Note when and where you usually smoke",
            "Delay each cigarette by 10 minutes",
            "Swap one trigger for a short walk",
            "Ask about mQuit services at a klinik kesihatan",
        ],
        "next_step": "Pick your most common trigger and delay that cigarette by 10 minutes this week.",
        "barrier_plan": "If cravings are strong, ask a clinic or pharmacist about quit support rather than relying on willpower alone.",
        "measure": "Cigarettes delayed or skipped per day",
        "guideline_sources": [SMOKING_SOURCE],
    }


def _cholesterol_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": "Swap saturated fats for fibre-rich foods",
        "priority": "high",
        "factor": factor.label,
        "difficulty": "easy",
        "reason": (
            f"{factor.detail} Eating patterns rich in fruit, vegetables, whole grains and legumes, with less "
            "saturated fat, support heart health. Ask a healthcare provider whether to repeat a lipid test."
        ),
        "timeframe": "Next 7 days",
        "specific_examples": _food_examples(
            ["cholesterol"],
            preferences,
            ["Oats or wholemeal bread for breakfast", "Dhal, tempeh or beans as protein",
             "Steamed or soup dishes instead of fried", "Fruit instead of kuih"],
        ),
        "next_step": "Add one fibre-rich food to breakfast or lunch tomorrow, and swap one fried dish this week.",
        "barrier_plan": "Eating out? Pick a dish with vegetables and skip the fried side or extra santan.",
        "measure": "Fibre-rich meals and fried-food swaps",
        "guideline_sources": [HEALTHY_EATING_SOURCE],
    }


def _glucose_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": "Cut sugary drinks",
        "priority": "medium",
        "factor": factor.label,
        "difficulty": "moderate",
        "reason": (
            f"{factor.detail} Raised blood sugar adds to cardiovascular risk. Fewer sugary drinks is a simple first "
            "change, and a healthcare provider can advise on testing."
        ),
        "timeframe": "Next 14 days",
        "specific_examples": _food_examples(
            ["glucose"],
            preferences,
            ["Plain water instead of soft drinks", "Ask for 'kurang manis' or 'kosong'",
             "Smaller rice portion, more vegetables", "Fruit instead of kuih"],
        ),
        "next_step": "Replace one sweetened drink a day with plain water or a 'kosong' drink this week.",
        "barrier_plan": "If you crave sweet drinks, step down gradually: 'kurang manis' first, then 'kosong'.",
        "measure": "Sweet drinks replaced per day",
        "guideline_sources": [SUGAR_SOURCE],
    }


def _activity_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": "Build up to 150 minutes of activity a week",
        "priority": "high",
        "factor": factor.label,
        "difficulty": "easy",
        "reason": (
            "You reported low activity. The Malaysian hypertension guideline advises at least 150 minutes of "
            "moderate-intensity activity a week, built up from short sessions."
        ),
        "timeframe": "Start this week",
        "specific_examples": [
            "10-minute brisk walk after dinner",
            "Take the stairs instead of the lift",
            "Chair exercises during TV time",
            "Wall push-ups or sit-to-stand",
        ],
        "next_step": "Do three 10-minute walks this week.",
        "barrier_plan": "If it rains or is too hot, walk indoors (mall, corridor) or do chair exercises at home.",
        "measure": "Active minutes per week",
        "guideline_sources": [ACTIVITY_SOURCE],
    }


def _weight_activity_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": "Walk after meals to support your weight",
        "priority": "medium",
        "factor": factor.label,
        "difficulty": "easy",
        "reason": (
            f"{factor.detail} Regular activity helps with gradual weight loss, which the Malaysian hypertension "
            "guideline links to lower blood pressure."
        ),
        "timeframe": "Start this week",
        "specific_examples": [
            "10-minute walk after dinner",
            "Walk to the nearby shop instead of driving",
            "Take the stairs for one or two floors",
            "Walk while on a phone call",
        ],
        "next_step": "Take three short walks after meals this week.",
        "barrier_plan": "Too hot outside? Walk in a mall or along a covered corridor.",
        "measure": "Walks completed this week",
        "guideline_sources": [WEIGHT_SOURCE, ACTIVITY_SOURCE],
    }


def _weight_diet_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": "Aim for gradual weight loss",
        "priority": "medium",
        "factor": factor.label,
        "difficulty": "moderate",
        "reason": (
            f"{factor.detail} The Malaysian hypertension guideline notes that losing weight lowers blood pressure, "
            "roughly 1 mmHg systolic for every 1 kg lost."
        ),
        "timeframe": "Start this week",
        "specific_examples": _food_examples(
            ["weight"],
            preferences,
            ["Suku-suku separuh plate: half vegetables", "Smaller rice portion at dinner",
             "Plain water instead of sweet drinks", "Fruit instead of kuih"],
        ),
        "next_step": "Weigh yourself once this week, then make one portion change.",
        "barrier_plan": "If the scale doesn't move, track waist size or how clothes fit; progress is often slow at first.",
        "measure": "Weekly weight recorded",
        "guideline_sources": [WEIGHT_SOURCE],
    }


def _alcohol_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    limit = rules()["alcohol"]["limit_drinks_per_day"]
    return {
        "title": "Cut down on alcohol, or avoid it",
        "priority": "medium",
        "factor": factor.label,
        "difficulty": "moderate",
        "reason": (
            "Alcohol raises blood pressure. The Malaysian hypertension guideline advises people who drink to have "
            f"fewer than {limit} drinks a day, and drinking less lowers blood pressure. Don't drink for your heart's sake."
        ),
        "timeframe": "Next 7 days",
        "specific_examples": [
            "Set alcohol-free days each week",
            "Alternate each drink with water",
            "Choose smaller servings",
        ],
        "next_step": "Pick two alcohol-free days this week and note your drinks on other days.",
        "barrier_plan": "At social events, start with a non-alcoholic drink and decide your limit before you arrive.",
        "measure": "Drinks per day, alcohol-free days",
        "guideline_sources": [ALCOHOL_SOURCE],
    }


def _missing_values_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": "Fill in your missing health values",
        "priority": "medium",
        "factor": factor.label,
        "difficulty": "easy",
        "reason": f"{factor.detail} Unknown values lower confidence in the screening estimate.",
        "timeframe": "Next 14 days",
        "specific_examples": [
            "BP from a home, pharmacy or clinic reading",
            "Cholesterol or sugar from a screening report",
            "Your height and weight",
        ],
        "next_step": "Get one missing value this week and run a new assessment with it.",
        "barrier_plan": "If you can't get a value yet, leave it as unknown and update it after your next check-up.",
        "measure": "Missing values recorded",
        "guideline_sources": [RISK_ASSESSMENT_SOURCE],
    }


def _diet_safe(examples: list[str], preferences: dict[str, Any]) -> list[str]:
    """Drop examples with a food the user's diets exclude (same word lists as the quality check)."""
    terms = [term for diet in preferences.get("diets") or [] for term in rules()["diet"]["forbidden_terms"].get(diet, [])]
    if not terms:
        return examples
    pattern = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(term) for term in terms) + r")(?![\w-])", re.IGNORECASE)
    return [example for example in examples if not pattern.search(example)]


def _healthy_plate_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    vegetarian = "vegetarian" in (preferences.get("diets") or [])
    protein = "A quarter tempeh, tofu, dhal or eggs" if vegetarian else "A quarter fish, chicken, tempeh, tofu or dhal"
    return {
        "title": "Fill your plate the Suku-Suku Separuh way",
        "priority": "medium",
        "factor": factor.label,
        "difficulty": "easy",
        "reason": (
            "The Malaysian healthy plate fills half the plate with vegetables and fruit, a quarter with whole grains "
            "and a quarter with protein, with plain water to drink."
        ),
        "timeframe": "This week",
        "specific_examples": _diet_safe(
            ["Half the plate vegetables, ulam or fruit", "A quarter brown rice, oats or wholemeal bread", protein, "Plain water with meals"],
            preferences,
        ),
        "next_step": "Build one meal a day this way.",
        "barrier_plan": "Eating out? Ask for extra vegetables and less rice, and pick a dish that isn't deep-fried.",
        "measure": "Healthy-plate meals",
        "guideline_sources": [PLATE_SOURCE, WHOLE_GRAIN_SOURCE],
        "target": "One Suku-Suku Separuh meal",
        "sessions_per_week": 3,
        "suggested_days": list(MWF),
    }


def _fish_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    servings = int(rules()["lifestyle"]["fish"]["servings_per_week"])
    return {
        "title": f"Eat fish {servings} times a week",
        "priority": "low",
        "factor": factor.label,
        "difficulty": "easy",
        "reason": f"The Malaysian CVD prevention guideline advises eating fish at least {servings} servings a week; oily fish such as kembong are good choices.",
        "timeframe": "This week",
        "specific_examples": ["Ikan kembong, grilled or steamed", "Patin or keli in a clear soup", "Sardines on wholemeal bread", "Steam or grill instead of deep-frying"],
        "next_step": "Plan your fish meals for this week.",
        "barrier_plan": "Fresh fish costly? Canned sardines or local fish like kembong cost less.",
        "measure": "Fish meals",
        "guideline_sources": [FISH_SOURCE],
        "target": "Fish meal, grilled or steamed",
        "sessions_per_week": servings,
        "suggested_days": spread_days(servings, ["tuesday", "friday"]),
    }


def _strength_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    days = int(rules()["lifestyle"]["strength"]["days_per_week"])
    return {
        "title": f"Strengthen your muscles {days} days a week",
        "priority": "low",
        "factor": factor.label,
        "difficulty": "moderate",
        "reason": "Strength exercises, alongside walking, help blood pressure, cholesterol and blood sugar, and keep your muscles strong.",
        "timeframe": "This week",
        "specific_examples": ["Sit-to-stand from a chair", "Wall push-ups", "Lift water bottles or a bag of rice", "Step-ups on the bottom stair"],
        "next_step": "Do a few simple strength moves at home, breathing normally (never hold your breath).",
        "barrier_plan": "Stop if you feel pain, dizziness or chest discomfort, and tell your doctor.",
        "measure": "Strength sessions",
        "guideline_sources": [STRENGTH_SOURCE, STRENGTH_FREQUENCY_SOURCE],
        "target": "Simple strength moves at home",
        "sessions_per_week": days,
        "suggested_days": spread_days(days, ["tuesday", "thursday"]),
    }


def _sitting_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    minutes = int(rules()["lifestyle"]["sitting"]["break_every_minutes"])
    return {
        "title": "Break up long sitting",
        "priority": "low",
        "factor": factor.label,
        "difficulty": "easy",
        "reason": "Long hours of sitting and screen time are linked to heart disease, and any movement is better than none.",
        "timeframe": "This week",
        "specific_examples": ["Stand up during TV ad breaks", "Walk around while on a phone call", "Set a timer at your desk", "Swap some screen time for a stroll"],
        "next_step": f"When sitting for a long time, stand up and move about every {minutes} minutes.",
        "barrier_plan": "Busy at a desk? Stand for calls or walk to a colleague instead of messaging.",
        "measure": "Days with regular breaks",
        "guideline_sources": [INACTIVITY_SOURCE],
        "target": f"Stand up every {minutes} minutes",
        "sessions_per_week": 5,
        "suggested_days": list(WEEKDAYS),
    }


def _sleep_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    sleep = rules()["lifestyle"]["sleep"]
    low, high = int(sleep["hours_min"]), int(sleep["hours_max"])
    return {
        "title": "Keep a regular sleep routine",
        "priority": "low",
        "factor": factor.label,
        "difficulty": "easy",
        "reason": (
            f"Sleeping less than {low} or more than {high} hours a night is linked to poorer heart health. "
            "If you snore and often feel sleepy in the day, ask a doctor about sleep apnoea."
        ),
        "timeframe": "This week",
        "specific_examples": [
            "Same bedtime and wake-up time",
            "Screens away before bed",
            "Less caffeine late in the day",
            "Snore and sleepy by day? Ask about sleep apnoea",
        ],
        "next_step": f"Pick a bedtime that gives you {low} to {high} hours of sleep, and keep it.",
        "barrier_plan": "Shift work or a late night? Get back to your routine the next day rather than sleeping in.",
        "measure": "Nights at your bedtime",
        "guideline_sources": [SLEEP_SOURCE],
        "target": f"{low} to {high} hours of sleep",
        "sessions_per_week": 5,
        "suggested_days": ["sunday", "monday", "tuesday", "wednesday", "thursday"],
    }


def _stress_item(factor: RiskFactor, assessment_input: dict[str, Any], preferences: dict[str, Any]) -> dict[str, Any]:
    minutes = int(rules()["lifestyle"]["stress"]["minutes_per_day"])
    return {
        "title": "Take a few minutes to unwind",
        "priority": "low",
        "factor": factor.label,
        "difficulty": "easy",
        "reason": "Ongoing stress at work or at home is linked to a higher risk of heart problems. A short, simple routine can help you manage it.",
        "timeframe": "This week",
        "specific_examples": ["Slow, deep breathing", "A short prayer or quiet time", "Talk with a friend or family member", "Feeling low for weeks? Talk to a doctor"],
        "next_step": f"Spend {minutes} minutes on slow breathing or quiet time.",
        "barrier_plan": "Hard to find time? Do it at the same moment each day, like before bed.",
        "measure": "Days with quiet time",
        "guideline_sources": [STRESS_SOURCE, RELAXATION_SOURCE],
        "target": f"{minutes} minutes of quiet time",
        "sessions_per_week": 5,
        "suggested_days": list(WEEKDAYS),
    }


def _medicine_item() -> dict[str, Any]:
    """Fixed wording (never written by the AI); allow-listed in action_plan_quality by its template id."""
    return {
        "title": "Take your medicines as prescribed",
        "priority": "high",
        "factor": "Medicines",
        "difficulty": "easy",
        "reason": (
            "Medicines your doctor prescribed for blood pressure, cholesterol or diabetes work best when taken "
            "as prescribed. Lifestyle changes work alongside them, not instead of them."
        ),
        "timeframe": "Every day",
        "specific_examples": [
            "Take them at the same time each day",
            "Use a pill box or a phone reminder",
            "Bring all your medicines to your next visit",
            "Side effects or worries? Ask your doctor or pharmacist",
        ],
        "next_step": "Take your medicines as your doctor prescribed; don't stop them without asking your doctor.",
        "barrier_plan": "Tend to forget? Link them to a daily routine like breakfast, or use Remind me.",
        "measure": "Days taken as prescribed",
        "guideline_sources": [ADHERENCE_SOURCE],
        "template_id": MEDICINE_TEMPLATE_ID,
    }


TEMPLATES: dict[tuple[str, Pillar], Callable[[RiskFactor, dict[str, Any], dict[str, Any]], dict[str, Any]]] = {
    ("high_risk", "habits"): _follow_up_item,
    ("blood_pressure", "diet"): _salt_item,
    ("blood_pressure", "habits"): _bp_monitoring_item,
    ("smoking", "habits"): _smoking_item,
    ("cholesterol", "diet"): _cholesterol_item,
    ("glucose", "diet"): _glucose_item,
    ("activity", "exercise"): _activity_item,
    ("weight", "exercise"): _weight_activity_item,
    ("weight", "diet"): _weight_diet_item,
    ("alcohol", "habits"): _alcohol_item,
    ("missing_inputs", "habits"): _missing_values_item,
    ("healthy_plate", "diet"): _healthy_plate_item,
    ("fish", "diet"): _fish_item,
    ("strength", "exercise"): _strength_item,
    ("sitting", "exercise"): _sitting_item,
    ("sleep", "habits"): _sleep_item,
    ("stress", "habits"): _stress_item,
}


def _activity_safety_item() -> dict[str, Any]:
    return {
        "title": "Ask your doctor which activity is safe for you",
        "priority": "high",
        "factor": "Activity safety",
        "difficulty": "easy",
        "reason": "Your answers or overall estimate mean activity should stay light for now, so check with a doctor before doing more.",
        "timeframe": "At your next visit",
        "specific_examples": [
            "Ask which activities are safe for you",
            "Ask how long and how often to be active",
            "Mention any dizziness or chest discomfort",
        ],
        "next_step": "Write down your questions about activity for your next visit.",
        "barrier_plan": "No visit booked? Ask at a klinik kesihatan or your usual GP.",
        "measure": "Questions asked",
        "guideline_sources": [FOLLOW_UP_SOURCE],
    }


def _bp_urgent_item(assessment_input: dict[str, Any]) -> dict[str, Any]:
    reading = bp_reading(assessment_input)
    timing = bp_follow_up(assessment_input) or "soon"
    return {
        "title": "See your doctor soon about your blood pressure",
        "priority": "high",
        "factor": "Blood pressure",
        "difficulty": "moderate",
        "reason": (
            (f"Your reported reading was {reading}. " if reading else "")
            + f"The Malaysian hypertension guideline says a reading this high should be evaluated by a doctor {timing}."
        ),
        "timeframe": timing.capitalize(),
        "specific_examples": [
            "Book at a klinik kesihatan or your usual GP",
            "Bring your readings and this assessment",
            "Ask when it is safe to be more active",
        ],
        "next_step": f"Book a blood pressure check with a doctor {timing}.",
        "barrier_plan": "Can't get an appointment in time? Go to a klinik kesihatan walk-in session.",
        "measure": "Appointment booked and attended",
        "guideline_sources": [FOLLOW_UP_SOURCE],
    }


def _prevention_item(pillar: Pillar, preferences: dict[str, Any], constraints: Any = None) -> dict[str, Any]:
    """A simple, safe habit for a pillar with no flagged factor."""
    items: dict[Pillar, dict[str, Any]] = {
        "exercise": {
            "title": "Walk after dinner",
            "priority": "medium",
            "factor": "Prevention",
            "difficulty": "easy",
            "reason": "Regular activity helps keep blood pressure and heart health on track.",
            "timeframe": "This week",
            "specific_examples": ["10-minute walk after dinner", "Take the stairs", "Stretch during TV time"],
            "next_step": "Take three 10-minute walks after dinner this week.",
            "barrier_plan": "On busy days, walk for five minutes; it still counts.",
            "measure": "Walks completed this week",
            "guideline_sources": [ACTIVITY_SOURCE],
        },
        "diet": {
            "title": "Add one extra serving of vegetables",
            "priority": "medium",
            "factor": "Prevention",
            "difficulty": "easy",
            "reason": "Plenty of fruit and vegetables and less salt help keep blood pressure on track.",
            "timeframe": "This week",
            "specific_examples": _food_examples(
                [], preferences, ["Ulam with lunch", "Fruit as a snack", "Extra vegetables in noodles"]
            ),
            "next_step": "Add vegetables or ulam to three meals this week.",
            "barrier_plan": "Eating out? Order a vegetable side or choose a dish that comes with vegetables.",
            "measure": "Meals with extra vegetables",
            "guideline_sources": [HEALTHY_LIVING_SOURCE],
        },
        "habits": {
            "title": "Check your blood pressure regularly",
            "priority": "low",
            "factor": "Monitoring",
            "difficulty": "easy",
            "reason": "High blood pressure often has no symptoms, so the guideline encourages measuring it regularly.",
            "timeframe": "This month",
            "specific_examples": [
                "Sit quietly for a minute first",
                "Take 2 readings, 1 minute apart",
                "Write the readings down",
            ],
            "next_step": "Take one reading this week at home, a pharmacy or a clinic.",
            "barrier_plan": "No monitor at home? Many pharmacies and clinics have one you can use.",
            "measure": "BP readings recorded",
            "guideline_sources": [HOME_BP_SOURCE],
        },
    }
    return _finish(items[pillar], f"general:{pillar}", "general", pillar, preferences, constraints)


def last_resort_item(pillar: Pillar, preferences: dict[str, Any] | None = None, constraints: Any = None) -> dict[str, Any]:
    """A pillar's item when the doctor's food limits block every template for it (no food or drink named)."""
    preferences = preferences or {}
    items: dict[Pillar, dict[str, Any]] = {
        "diet": {
            "title": "Follow your doctor's food advice",
            "priority": "medium",
            "factor": "Doctor's food advice",
            "difficulty": "easy",
            "reason": "Your doctor gave you food limits. Keeping to them is the most useful food step for you right now.",
            "timeframe": "This week",
            "specific_examples": [
                "List the foods your doctor asked you to limit",
                "Check labels when shopping",
                "Ask your doctor or a dietitian for swaps that fit",
            ],
            "next_step": "Write down the foods your doctor asked you to limit and keep the list on your phone.",
            "barrier_plan": "Not sure if something fits? Note it down and ask at your next visit.",
            "measure": "Days you kept to the list",
            "target": "Keep to my doctor's food list",
            "sessions_per_week": 3,
            "suggested_days": MWF,
        },
        "exercise": {
            "title": "Move a little more each day",
            "priority": "medium",
            "factor": "Prevention",
            "difficulty": "easy",
            "reason": "Short, easy movement breaks are a safe way to be a little more active.",
            "timeframe": "This week",
            "specific_examples": ["Stand up during TV adverts", "Take the long way to the door", "Stretch gently after waking"],
            "next_step": "Take three short movement breaks this week, at an easy pace.",
            "barrier_plan": "On busy days, one short break still counts.",
            "measure": "Movement breaks this week",
            "target": "5-minute movement break",
            "sessions_per_week": 3,
            "suggested_days": MWF,
        },
        "habits": {
            "title": "Review your plan once a week",
            "priority": "low",
            "factor": "Routine",
            "difficulty": "easy",
            "reason": "A short weekly look at your plan helps you keep going and spot what to ask your doctor.",
            "timeframe": "This week",
            "specific_examples": ["Pick a fixed day", "Tick off what you did", "Note one question for your doctor"],
            "next_step": "Choose one day this week to look over your plan for five minutes.",
            "barrier_plan": "Set a phone reminder so you don't forget.",
            "measure": "Weekly reviews done",
            "target": "Weekly plan review",
            "sessions_per_week": 1,
            "suggested_days": ["sunday"],
        },
    }
    item = {key: value for key, value in items[pillar].items() if key not in ("target", "sessions_per_week", "suggested_days")}
    goal = items[pillar]
    item.update(target=goal["target"], sessions_per_week=goal["sessions_per_week"], suggested_days=list(goal["suggested_days"]))
    return _finish(item, f"last_resort:{pillar}", "general", pillar, preferences, constraints)


def _summary(items: list[dict[str, Any]]) -> str:
    focus = ", ".join(dict.fromkeys(item["factor"].lower() for item in items[:3]))
    return f"Simple actions for exercise, diet and habits, focusing on {focus}."


__all__ = ["PILLARS", "generate_fallback_plan", "fallback_item_for", "template_for"]
