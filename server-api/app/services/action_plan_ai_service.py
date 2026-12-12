import json
import os
from typing import Any

from app.models import ActionPlanItemPayload, ActionPlanPayload
from app.services import chatbot_rag_service
from app.services.action_plan_constraints import PROMPT_EXCLUDE
from app.services.action_plan_pillars import PILLARS, allowed_pillars
from app.services.action_plan_lifestyle import lifestyle_topics
from app.services.action_plan_quality import allowed_numbers, corpus_numbers
from app.services.food_swaps import select_food_swaps
from app.services.guideline_sources import MALAYSIAN_SOURCE_IDS
from app.services.action_plan_factors import RiskFactor, bp_follow_up, ordered_factors, shap_drivers, without_excluded


DEFAULT_ACTION_PLAN_MODEL = "gpt-4.1-mini"
# Low temperature for consistent, reproducible plans (override with OPENAI_ACTION_PLAN_TEMPERATURE).
DEFAULT_TEMPERATURE = 0.2
# Bump when the prompt or output schema changes; saved with every plan (with a hash of the prompt text).
PROMPT_VERSION = "action-plan-2026-12-12"
OPENAI_TIMEOUT_SECONDS = 45.0
EXCERPTS_PER_FACTOR = 2
MAX_EXCERPTS = 10
GENERAL_GUIDELINE_QUERY = "healthy living recommendations: salt, physical activity, alcohol, potassium, weight"


def action_plan_model() -> str:
    return os.getenv("OPENAI_ACTION_PLAN_MODEL", DEFAULT_ACTION_PLAN_MODEL)


def temperature() -> float:
    return float(os.getenv("OPENAI_ACTION_PLAN_TEMPERATURE", DEFAULT_TEMPERATURE))


def generation_settings() -> dict[str, Any]:
    """Saved in each plan's metadata so a plan can be traced to the prompt, model and settings that wrote it."""
    import hashlib

    digest = hashlib.sha256(_system_prompt().encode("utf-8")).hexdigest()[:12]
    return {"prompt_version": f"{PROMPT_VERSION}+{digest}", "ai_model": action_plan_model(), "temperature": temperature()}


def openai_available() -> bool:
    return bool(os.getenv("OPENAI_API_KEY"))


def _client() -> Any:
    if not openai_available():
        raise RuntimeError("OPENAI_API_KEY is not configured")
    try:
        from openai import OpenAI
    except ImportError as error:
        raise RuntimeError("openai package is not installed") from error
    return OpenAI(api_key=os.getenv("OPENAI_API_KEY"), timeout=OPENAI_TIMEOUT_SECONDS)


def _shared_context(
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    factors: list[RiskFactor],
    excerpts: list[dict[str, Any]],
    preferences: dict[str, Any] | None,
    constraints: Any = None,
    topics: list[RiskFactor] | None = None,
) -> dict[str, Any]:
    drivers = shap_drivers(assessment)
    context: dict[str, Any] = {
        "assessment": _assessment_context(assessment),
        "assessment_input": _input_context(assessment_input),
        # Already in plan order: follow-up first, then the model's SHAP drivers, then the rest.
        "flagged_factors": [
            {
                "factor_key": factor.key,
                "factor": factor.label,
                "detail": factor.detail,
                "model_driver_rank": drivers[factor.key].rank if factor.key in drivers else None,
                "pillars": list(allowed_pillars(factor.key)),
            }
            for factor in factors
        ],
        # Everyday Malaysian swaps matching the flagged factors and the user's diets; use them in diet items.
        "local_food_swaps": select_food_swaps(
            [factor.key for factor in factors], (preferences or {}).get("diets") or [], limit=8
        ),
        # Everyday topics (not risk drivers) for any room left after the flagged factors.
        "lifestyle_topics": [
            {"factor_key": topic.key, "topic": topic.label, "detail": topic.detail, "pillars": list(allowed_pillars(topic.key))}
            for topic in topics or []
        ],
        "user_preferences": _preferences_context(preferences),
        "bp_follow_up_from_guideline": bp_follow_up(assessment_input),
        "guideline_excerpts": [
            {key: excerpt[key] for key in ("ref", "source", "page", "section", "text")} for excerpt in excerpts
        ],
    }
    if constraints is not None:
        # Limits decided by rules before this call; the plan must stay inside them.
        context["constraints"] = constraints.model_dump(exclude=PROMPT_EXCLUDE)
        required = constraints.habits.required_factor_keys
        if "bp_urgent" in required:
            # Very high blood pressure: no exercise; a high-priority "see your doctor soon" habit instead.
            context["flagged_factors"].insert(0, BP_URGENT_FACTOR)
        elif "activity_safety" in required:
            # Its own habits factor, so the "ask your doctor" item is not filed under an exercise factor.
            context["flagged_factors"].append(ACTIVITY_SAFETY_FACTOR)
    return context


ACTIVITY_SAFETY_FACTOR = {
    "factor_key": "activity_safety",
    "factor": "Activity safety",
    "detail": "Exercise is restricted to light activity until a doctor advises which activity is safe.",
    "model_driver_rank": None,
    "pillars": ["habits"],
}


BP_URGENT_FACTOR = {
    "factor_key": "bp_urgent",
    "factor": "Very high blood pressure",
    "detail": "The reading is in the range the guideline says needs a doctor's evaluation soon. No exercise actions until then.",
    "model_driver_rank": None,
    "pillars": ["habits"],
}


def _factor_keys(factors: list[RiskFactor], constraints: Any) -> list[str]:
    keys = [factor.key for factor in factors]
    required = constraints.habits.required_factor_keys if constraints is not None else []
    if "bp_urgent" in required:
        keys.insert(0, "bp_urgent")
    elif "activity_safety" in required:
        keys.append("activity_safety")
    return keys


ALL_BARRIERS = ["busy", "low_energy", "cost", "forgetful", "motivation"]


def _barriers(preferences: dict[str, Any] | None) -> list[str]:
    """Barriers the user picked (the schema's helps_with may only use these)."""
    return [barrier for barrier in (preferences or {}).get("main_barriers") or [] if barrier in ALL_BARRIERS] or ALL_BARRIERS


def _open_pillars(constraints: Any) -> list[str]:
    """Pillars the AI may use: no exercise when blood pressure is very high."""
    if constraints is not None and not constraints.exercise.allowed:
        return [pillar for pillar in PILLARS if pillar != "exercise"]
    return list(PILLARS)


def generate_ai_action_plan(
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None = None,
    constraints: Any = None,
) -> tuple[ActionPlanPayload, set[str]]:
    """The plan, plus every number the quality check may accept (from excerpts, follow-up and inputs)."""
    client = _client()
    factors = without_excluded(ordered_factors(assessment, assessment_input), constraints)
    topics = lifestyle_topics(assessment_input, preferences, constraints)
    excerpts = _guideline_excerpts([*factors, *topics])
    factor_keys = _factor_keys(factors, constraints) + [topic.key for topic in topics]

    response = client.responses.create(
        model=action_plan_model(),
        temperature=temperature(),
        input=[
            {"role": "system", "content": _system_prompt()},
            {
                "role": "user",
                "content": json.dumps(
                    _shared_context(assessment, assessment_input, factors, excerpts, preferences, constraints, topics), default=str
                ),
            },
        ],
        text={
            "format": {
                "type": "json_schema",
                "name": "action_plan",
                "schema": _action_plan_schema(factor_keys, _open_pillars(constraints), _barriers(preferences)),
                "strict": True,
            }
        },
    )

    parsed = json.loads(response.output_text)
    by_ref = {excerpt["ref"]: excerpt for excerpt in excerpts}
    for item in parsed.get("items", []):
        item["guideline_sources"] = _sources_for_refs(item.pop("source_refs", []), by_ref)
    return ActionPlanPayload(**parsed), _numbers_allowed(excerpts, assessment_input, factors)


def generate_ai_alternative_item(
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    current_item: dict[str, Any],
    other_titles: list[str],
    preferences: dict[str, Any] | None = None,
    feedback: list[str] | None = None,
    constraints: Any = None,
) -> tuple[ActionPlanItemPayload, set[str]]:
    """One replacement action for the same factor as `current_item`, different from it and the others.

    `feedback` lists problems the quality check found in a previous attempt, so the AI can avoid them.
    """
    client = _client()
    all_factors = [
        *without_excluded(ordered_factors(assessment, assessment_input), constraints),
        *lifestyle_topics(assessment_input, preferences, constraints),
    ]
    key = current_item.get("factor_key") or "general"
    factors = [factor for factor in all_factors if factor.key == key] or all_factors[:1]
    excerpts = _guideline_excerpts(factors)

    context = _shared_context(assessment, assessment_input, factors, excerpts, preferences, constraints)
    context["replace_item"] = {
        field: current_item.get(field) for field in ("title", "factor", "pillar", "next_step", "specific_examples")
    }
    context["other_items_in_plan"] = other_titles
    if feedback:
        context["fix_these_problems"] = feedback

    response = client.responses.create(
        model=action_plan_model(),
        temperature=temperature(),
        input=[
            {"role": "system", "content": _system_prompt() + "\n\n" + _alternative_instructions()},
            {"role": "user", "content": json.dumps(context, default=str)},
        ],
        text={
            "format": {
                "type": "json_schema",
                "name": "action_item",
                "schema": _item_schema([key], [current_item.get("pillar") or allowed_pillars(key)[0]], _barriers(preferences)),
                "strict": True,
            }
        },
    )
    parsed = json.loads(response.output_text)
    by_ref = {excerpt["ref"]: excerpt for excerpt in excerpts}
    parsed["guideline_sources"] = _sources_for_refs(parsed.pop("source_refs", []), by_ref)
    return ActionPlanItemPayload(**parsed), _numbers_allowed(excerpts, assessment_input, all_factors)


def _numbers_allowed(
    excerpts: list[dict[str, Any]], assessment_input: dict[str, Any], factors: list[RiskFactor]
) -> set[str]:
    # Factor details carry values derived from the inputs (e.g. the estimated BMI), so they count too. Figures
    # anywhere in the indexed guideline corpus are accepted, not only those in the retrieved excerpts.
    return set(corpus_numbers()) | allowed_numbers(
        *(excerpt["text"] for excerpt in excerpts),
        *(factor.detail for factor in factors),
        bp_follow_up(assessment_input) or "",
        _input_context(assessment_input),
    )


PREFERENCE_TEXT = {
    "time_per_day": {"5-10": "5 to 10 minutes a day", "15-20": "15 to 20 minutes a day", "30+": "30 minutes or more a day"},
    "main_barriers": {
        "busy": "a busy schedule",
        "low_energy": "low energy or tiredness",
        "cost": "cost (prefers free or low-cost options)",
        "forgetful": "forgetting to do it",
        "motivation": "staying motivated",
    },
    "readiness": {
        "start_small": "wants to start small",
        "somewhat_ready": "somewhat ready for change",
        "very_ready": "very ready for change",
    },
    "diets": {
        "halal": "eats halal food only",
        "vegetarian": "vegetarian (no meat, poultry or fish)",
    },
}


def _preferences_context(preferences: dict[str, Any] | None) -> dict[str, str] | None:
    if not preferences:
        return None
    context: dict[str, str] = {}
    for field, value in preferences.items():
        if field not in PREFERENCE_TEXT:
            continue
        values = value if isinstance(value, list) else [value]
        words = [PREFERENCE_TEXT[field].get(str(item), str(item)) for item in values]
        if field == "diets" and not words:
            words = ["no dietary restriction"]
        context[field] = "; ".join(words)
    return context


def _alternative_instructions() -> str:
    return """
Replacement task:
- Write exactly ONE action item that replaces replace_item. It must address the same factor (use the same
  factor_key) but take a clearly different approach: a different activity, food swap or routine. Do not
  repeat replace_item's title, next_step or examples, and do not duplicate other_items_in_plan.
- All content, safety and preference rules above still apply.
- If fix_these_problems is present, a previous version broke the rules listed there; make sure this one does not.
""".strip()


def _guideline_excerpts(factors: list) -> list[dict[str, Any]]:
    """Retrieve guideline passages for each flagged factor and give each a short ref (G1, G2, ...)."""
    queries = {factor.key: factor.guideline_query for factor in factors} or {"general": GENERAL_GUIDELINE_QUERY}
    hits_by_factor = chatbot_rag_service.search_guidelines(
        queries, per_query=EXCERPTS_PER_FACTOR, source_ids=MALAYSIAN_SOURCE_IDS
    )

    excerpts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for key in queries:
        for hit in hits_by_factor.get(key, []):
            if hit["id"] in seen or len(excerpts) >= MAX_EXCERPTS:
                continue
            seen.add(hit["id"])
            excerpts.append(
                {
                    "ref": f"G{len(excerpts) + 1}",
                    "source": hit["source_name"],
                    "page": hit.get("page"),
                    "section": hit.get("topic") or "",
                    "text": hit["content"],
                }
            )
    return excerpts


def _sources_for_refs(refs: list[str], by_ref: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    sources = []
    for ref in dict.fromkeys(refs):  # de-duplicate, keep order
        excerpt = by_ref.get(ref)
        if excerpt:  # drop refs the model invented
            sources.append(
                {"source_name": excerpt["source"], "page": excerpt["page"], "section": excerpt["section"]}
            )
    return sources


def _assessment_context(assessment: dict[str, Any]) -> dict[str, Any]:
    return {
        "risk_score": assessment.get("risk_score"),
        "risk_category": assessment.get("risk_category"),
        "confidence_level": assessment.get("confidence_level"),
        "estimated_inputs": assessment.get("estimated_inputs"),
        "missing_inputs": assessment.get("missing_inputs"),
        "explanation": assessment.get("explanation"),
    }


def _input_context(assessment_input: dict[str, Any]) -> dict[str, Any]:
    # Only the health inputs; identifiers, timestamps and internal keys ("_...") are not needed by the model.
    return {
        key: value
        for key, value in assessment_input.items()
        if key not in {"assessment_id", "assessment_input_id", "user_id", "created_at", "updated_at"} and not key.startswith("_")
    }


def _system_prompt() -> str:
    return """
You write practical cardiovascular self-management action plans for general (non-clinician) users in Malaysia.
The input contains the user's screening result, their health inputs, the risk factors flagged from those inputs,
and excerpts from Malaysian clinical practice guidelines (each with a ref such as "G1").

Pillar rules (the plan is organised into Exercise, Diet and Habits):
- Give every item a pillar: "exercise" (physical activity), "diet" (food and drink) or "habits" (monitoring,
  smoking, alcohol, check-ups, routines). An item's pillar must be one of its factor's "pillars".
- Produce at least one item for each of the three pillars (3 to 6 items in total), except exercise when
  constraints.exercise.allowed is false (then no exercise items at all). A factor with two pillars
  (e.g. blood pressure: a lower-salt diet item and a home BP monitoring habit) may produce one item in each.
  If no flagged factor fits a pillar, add a simple prevention item for it with factor_key "general".
- Diet items: use Malaysian foods and eating-out situations; prefer the swaps in local_food_swaps. Pair any
  "eat less" item with at least one positive "add" diet item when there is room: more vegetables and fruit,
  fish, whole grains, or the Malaysian Suku-Suku Separuh (#QuarterQuarterHalf) plate.
- lifestyle_topics (healthy plate, muscle strength, sleep, stress, less sitting, fish) are not risk drivers.
  Use them only for room left after the flagged factors, with factor_key set to the topic's factor_key. Never
  say the model found them raise the estimate.

Content rules:
- Build the plan around flagged_factors, in the order given (most important first). The order comes from the
  risk model's SHAP explanation: model_driver_rank 1 is the factor that raises this user's estimate most.
  Keep that order. Usually one item per factor and pillar. Combine closely related factors only when it
  makes the plan simpler. Set each item's factor_key to the factor_key of the factor it addresses, or
  "general" for a prevention item that is not tied to one factor.
- reason is shown on the card as "Why this matters for you", next to the model's risk-driver rank (the app adds
  the rank itself, so do not repeat it). Connect it to the user's own value when there is one.
- If nothing is flagged, write a short prevention plan (activity, healthy eating, regular blood pressure checks).
- Ground each item's reason and targets in the guideline excerpts when one is relevant, and list the refs you
  used in source_refs. Use an empty source_refs list when no excerpt supports the item. Never cite a ref
  that is not in the input. Never write refs such as "(G1)" inside any text field; the app shows sources itself.
- Only use numeric targets (for example minutes of activity per week, drinks per day, follow-up timing, home
  blood pressure routine) that appear in the excerpts or in bp_follow_up_from_guideline. Do not invent figures.
- If bp_follow_up_from_guideline is set, the blood pressure item must say to have the reading checked by a
  healthcare provider in that timeframe.
- Be specific and local: name concrete foods, swaps and routines common in Malaysia (for example less kuah or
  gravy, plain water instead of sweetened drinks, brown rice, ulam, tempeh, fruit instead of kuih), short
  walks, chair exercises, stairs. Avoid vague advice such as "eat healthy" or "exercise more".
- Each item needs a concrete next_step the user can do this week, a realistic barrier_plan, and a countable
  measure written as an instruction in sentence case that starts with a verb (for example "Log your walks
  this week", "Log your home BP readings", "Log your doctor visit").
- The plan title may only name topics that have an item in this plan (do not mention smoking, alcohol or
  weight unless an item covers it).
- Write reason in plain language and connect it to the user's own value from flagged_factors.

Length rules (the app shows these on small cards; be brief and plain, no filler):
- title: at most 6 words. summary: one sentence, at most 20 words.
- reason: at most 2 short sentences (about 35 words). next_step: at most 15 words.
- barrier_plan: at most 20 words. measure: at most 8 words. timeframe: at most 5 words.
- specific_examples: 3 or 4 items, each at most 8 words.

Goal rules (the app shows each action as one simple goal the user ticks off on the days they do it):
- target: one short, concrete habit with its size, e.g. "10-minute brisk walk", "plain water instead of one
  sweet drink", "2 home BP readings". No more than 8 words, in sentence case. A one-off task starts with a
  verb, e.g. "Complete 1 doctor consultation".
- sessions_per_week: how many times a week (1 to 7). Start small means 2 to 3; a one-off task (such as
  booking a check-up) is 1.
- suggested_days: exactly sessions_per_week weekdays, spread out (e.g. 3 -> monday, wednesday, friday);
  an empty list only for a one-off task.
- The goal is a comfortable starting point that matches next_step. Do not plan weeks ahead or describe how it
  will grow.

Personalisation rules (when user_preferences is given):
- time_per_day: size every next_step so it fits the time the user said they have each day.
- main_barriers: the user may list several; constraints.barriers gives the tactic for each. Make each
  barrier_plan use the tactic for the barrier most relevant to that item, set helps_with to the barriers its
  barrier_plan really addresses (empty if none), and cover every listed barrier in at least one item.
- readiness: if they want to start small, write 2 to 3 items, mark them "easy" where possible, and keep each
  next_step very small. If very ready, items may be more ambitious but must stay realistic.
- diets: every food example must fit all of them. Halal: no pork, lard or alcohol. Vegetarian: no meat,
  poultry or fish (use tofu, tempeh, dhal, eggs or dairy instead).

Constraint rules (when constraints is given; these limits were set by rules and are not negotiable):
- Exercise items: sessions_per_week never above constraints.exercise.max_sessions_per_week; no session longer
  than constraints.exercise.max_minutes_per_session minutes (weekly totals such as "150 minutes a week" are
  fine in reason). Describe intensity with constraints.exercise.intensity_description (the talk test); never
  give heart-rate numbers, bpm or "% of max".
- If constraints.exercise.allowed is false: write NO exercise items and do not ask for any physical activity in
  any item. When constraints.exercise.restricted_reason is "very_high_blood_pressure", the first item is the
  "bp_urgent" habit (pillar "habits", priority "high"): see a doctor soon about the blood pressure reading, within
  the timing in bp_follow_up_from_guideline.
- If constraints.exercise.restricted is true: exercise items use only light activity (easy walking,
  gentle stretching); never brisk, jogging, running or vigorous activity. The item about asking a doctor
  which activity is safe uses factor_key "activity_safety" and pillar "habits".
- Diet items: never use any word in constraints.diet.forbidden_terms; focus on constraints.diet.focus.
- No item, in any pillar, may use a word in constraints.diet.clinical_forbidden_terms (the user's doctor asked
  them to avoid these). Never suggest salt substitutes or potassium salt.
- Include a habits item for each requirement in constraints.habits.required.
- constraints.doctor (when present) holds the user's doctor's standing instructions: include an item for each
  factor_key in constraints.doctor.topics_include; never write about constraints.doctor.topics_exclude.

Safety rules:
- This is a screening estimate, not a diagnosis. Do not diagnose disease or say the user "has" a condition.
- Do not recommend, name, start, stop or change any medication or supplement, and do not write about taking
  medicines at all (the app adds a fixed, hand-written medicine item when it applies).
- Never present alcohol as good for the heart or suggest drinking for health; for people who drink, the
  advice is to cut down or avoid it.
- Do not make emergency claims. Use the provided risk_score and risk_category; do not invent new ones.
- Encourage professional follow-up for high risk, readings at or above guideline thresholds, or unclear values.
Return only JSON matching the schema.
""".strip()


def _action_plan_schema(factor_keys: list[str], pillars: list[str] | None = None, barriers: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "title": {"type": "string"},
            "summary": {"type": "string"},
            "items": {
                "type": "array",
                "items": _item_schema(factor_keys, pillars, barriers),
                "minItems": 2,
                "maxItems": 6,
            },
            "disclaimer": {"type": "string"},
        },
        "required": ["title", "summary", "items", "disclaimer"],
    }


def _item_schema(factor_keys: list[str], pillars: list[str] | None = None, barriers: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "title": {"type": "string"},
            "priority": {"type": "string", "enum": ["low", "medium", "high"]},
            "factor": {"type": "string"},
            "factor_key": {"type": "string", "enum": list(dict.fromkeys([*factor_keys, "general"]))},
            "pillar": {"type": "string", "enum": list(pillars or PILLARS)},
            "difficulty": {"type": "string", "enum": ["easy", "moderate", "hard"]},
            "reason": {"type": "string"},
            "timeframe": {"type": "string"},
            "specific_examples": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 1,
                "maxItems": 4,
            },
            "next_step": {"type": "string"},
            "barrier_plan": {"type": "string"},
            "measure": {"type": "string"},
            "target": {"type": "string"},
            "sessions_per_week": {"type": "integer", "enum": [1, 2, 3, 4, 5, 6, 7]},
            "suggested_days": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"],
                },
            },
            "helps_with": {"type": "array", "items": {"type": "string", "enum": list(barriers or ALL_BARRIERS)}},
            "source_refs": {"type": "array", "items": {"type": "string"}},
        },
        "required": [
            "title",
            "priority",
            "factor",
            "factor_key",
            "pillar",
            "difficulty",
            "reason",
            "timeframe",
            "specific_examples",
            "next_step",
            "barrier_plan",
            "measure",
            "target",
            "sessions_per_week",
            "suggested_days",
            "helps_with",
            "source_refs",
        ],
    }
