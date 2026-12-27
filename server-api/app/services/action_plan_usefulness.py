"""Usefulness checks for action plans: is each action specific, personal and easy to follow?

These checks only SCORE a plan, for evaluation (scripts/eval_action_plans.py) and to show where the generator
falls short. They never block, change or replace an item: safety and limits are action_plan_quality's job.

Item checks, each "pass", "fail" or "not_applicable":
- no_personal_value: the reason names none of the patient's own values for the item's factor.
- no_local_food: a diet item names no Malaysian food or drink.
- vague: a text field uses a generic phrase such as "eat healthy" or "exercise more".
- too_long: a field is over its word limit (the same limits the prompt gives the AI).
- goal_mismatch: the goal (target) and the first step (next_step) are about different activities.

Plan measures: driver_coverage, barrier_coverage, pillar_coverage and ai_share.

Lists and limits live in config/action_plan_rules.yaml (`usefulness:`). Results hold codes, counts and field
names only: never the item text or the patient's values.
"""

import re
from functools import lru_cache
from typing import Any, Literal

from app.services.action_plan_constraints import rules
from app.services.action_plan_factors import personal_terms, shap_drivers
from app.services.food_swaps import all_swaps

Result = Literal["pass", "fail", "not_applicable"]
CHECKS = ("no_personal_value", "no_local_food", "vague", "too_long", "goal_mismatch")
PILLARS = ("exercise", "diet", "habits")
TEXT_FIELDS = ("title", "reason", "timeframe", "next_step", "barrier_plan", "measure", "target")
# The fixed, hand-written medicine template: the AI never writes it (see action_plan_fallback_service).
FIXED_TEMPLATE_IDS = frozenset({"medicine_adherence"})
# Safety items whose vetted wording the AI must not rewrite: the medicine habit, "see your doctor soon about your
# blood pressure" and "ask your doctor which activity is safe".
NOT_AI_WRITABLE_FACTOR_KEYS = frozenset({"medicine_adherence", "bp_urgent", "activity_safety"})
# The neutral diet item used when the doctor's food limits block every diet template: it names no food on purpose.
NO_FOOD_FACTOR_LABELS = frozenset({"doctor's food advice"})
# Factor keys whose item is about a clinical restriction rather than food choices (no food expected).
NO_FOOD_FACTOR_KEYS = frozenset({"fluid_restriction"})


def config() -> dict[str, Any]:
    return rules()["usefulness"]


def word_limits() -> dict[str, int]:
    return {field: int(limit) for field, limit in config()["word_limits"].items()}


@lru_cache(maxsize=1)
def _vague_pattern() -> re.Pattern[str]:
    return _phrases_pattern(config()["vague_phrases"])


@lru_cache(maxsize=1)
def _allowed_context_pattern() -> re.Pattern[str]:
    return _phrases_pattern(config().get("vague_allowed_contexts") or [])


@lru_cache(maxsize=1)
def _local_food_pattern() -> re.Pattern[str]:
    return _phrases_pattern([*config()["local_foods"], *swap_dish_names()])


@lru_cache(maxsize=1)
def _activity_patterns() -> dict[str, re.Pattern[str]]:
    return {group: _phrases_pattern(words) for group, words in config()["activity_groups"].items()}


def swap_dish_names() -> list[str]:
    """Dish and drink names from the food swap list ("instead_of"), e.g. "Nasi lemak", "Teh tarik"."""
    names = []
    for swap in all_swaps():
        text = re.sub(r"\([^)]*\)", "", str(swap.get("instead_of", ""))).lower()
        for part in re.split(r",| with | or | at |/", text):
            part = re.sub(r"^(a|an|the)\s+", "", part.strip())
            if 3 <= len(part) <= 30:
                names.append(part)
    return list(dict.fromkeys(names))


def _phrases_pattern(phrases: list[str]) -> re.Pattern[str]:
    alternatives = sorted({_normalise(str(phrase)) for phrase in phrases if str(phrase).strip()}, key=len, reverse=True)
    # A space in a phrase also matches a hyphen ("teh o" = "teh-o").
    body = "|".join(re.escape(phrase).replace(r"\ ", " ").replace(" ", r"[\s-]+") for phrase in alternatives) or r"(?!x)x"
    return re.compile(rf"(?<![\w]){'(?:' + body + ')'}(?![\w])")


def _normalise(text: str) -> str:
    text = str(text or "").lower().replace("’", "'").replace("–", "-")
    text = re.sub(r"\s*/\s*", "/", text)
    return re.sub(r"\s+", " ", text).strip()


def _words(text: str) -> int:
    return len(re.findall(r"[^\s]+", str(text or "")))


def _target(item: dict[str, Any]) -> str:
    goal = item.get("goal")
    if isinstance(goal, dict) and goal.get("target"):
        return str(goal["target"])
    return str(item.get("target") or "")


def _texts(item: dict[str, Any]) -> dict[str, str]:
    texts = {field: str(item.get(field) or "") for field in TEXT_FIELDS if field != "target"}
    texts["target"] = _target(item)
    for index, example in enumerate(item.get("specific_examples") or []):
        texts[f"specific_examples[{index}]"] = str(example or "")
    return texts


# ---------- item checks ----------


# How each measured factor may be written: the typed units of action_plan_grounding.claims, and the words that say
# what a number without a unit measures ("your cholesterol was 6.2").
_MEASURES: dict[str, tuple[frozenset[str], re.Pattern[str]]] = {
    "bp": (frozenset({"bp", "systolic", "mmhg"}), re.compile(r"\b(blood pressure|bp|systolic|reading|top number)\b")),
    "bmi": (frozenset({"bmi"}), re.compile(r"\bbmi\b")),
    "kg": (frozenset({"kg"}), re.compile(r"(?!)")),  # a weight needs its unit
    "mmol/l": (frozenset({"mmol/l"}), re.compile(r"\bcholesterol\b")),
    "%": (frozenset({"%"}), re.compile(r"(?!)")),
}
_FACTOR_MEASURE = {"blood_pressure": "bp", "bp_urgent": "bp", "weight": "bmi", "cholesterol": "mmol/l", "high_risk": "%"}
# "reported" and "estimated": the app's own wording for the patient's inputs ("Estimated BMI about 31.8 from reported height").
_ABOUT_THE_PATIENT = re.compile(r"\b(your|you|you're|reported|recorded|estimated (?:bmi|risk))\b")
_OTHER_UNIT = re.compile(r"\s*(?:mg|kg|cm|g\b|grams?|%|minutes?|steps?|days?)")


def _states_measurement(reason: str, factor_key: str, numeric_terms: list[str]) -> bool:
    """A sentence about the patient gives one of their own measurements, as the same kind of quantity.

    Read with the number check's typed parser, so wording ("BMI is about 32") doesn't matter, while the same digits
    as another quantity ("walk 145 steps"), or in a general statement ("a BMI of 32 is ..."), earn nothing.
    """
    from app.services.action_plan_grounding import claims  # late import: grounding's checks sit above this module

    accepted: dict[str, set[str]] = {}
    for term in numeric_terms:
        measure = "kg" if "kg" in term else _FACTOR_MEASURE.get(factor_key)
        value = re.search(r"\d+(?:\.\d+)?(?:/\d+)?", term)
        if measure and value:
            accepted.setdefault(measure, set()).add(value[0])
    for sentence in re.split(r"(?<=[.!?;])\s+", reason):
        about_patient = bool(_ABOUT_THE_PATIENT.search(sentence))
        for quantity, kind in claims(sentence):
            if not about_patient and (quantity.unit != "bp" or kind == "guideline"):
                continue  # an exact reading pair ("a reading of 145/92") is specific enough on its own
            for measure, values in accepted.items():
                units, words = _MEASURES[measure]
                if quantity.value not in values:
                    continue
                bare = quantity.unit in ("", "wrong_unit") and words.search(sentence) and not re.search(
                    re.escape(quantity.value) + _OTHER_UNIT.pattern, sentence)
                if quantity.unit in units or bare:
                    return True
    return False


def check_personal_value(item: dict[str, Any], terms: list[str]) -> tuple[Result, str | None]:
    """`terms` (action_plan_factors.personal_terms) are also sent to the slot writer, so they stay as they are: terms
    with a number are read as measurements here, the others (categories, habits) as phrases."""
    if not terms:
        return "not_applicable", None
    reason = _normalise(item.get("reason") or "")
    numeric = [term for term in terms if re.search(r"\d", term)]
    phrases = [term for term in terms if term not in numeric]
    if phrases and _phrases_pattern(phrases).search(reason):
        return "pass", None
    if numeric and _states_measurement(reason, str(item.get("factor_key") or ""), numeric):
        return "pass", None
    return "fail", "reason does not mention the patient's own value"


def check_local_food(item: dict[str, Any]) -> tuple[Result, str | None]:
    if item.get("pillar") != "diet":
        return "not_applicable", None
    if item.get("factor_key") in NO_FOOD_FACTOR_KEYS or _normalise(item.get("factor") or "") in NO_FOOD_FACTOR_LABELS:
        return "not_applicable", None
    fields = [item.get("next_step"), item.get("title"), _target(item), *(item.get("specific_examples") or [])]
    if any(_local_food_pattern().search(_normalise(text or "")) for text in fields):
        return "pass", None
    return "fail", "diet item names no Malaysian food or drink"


def check_vague(item: dict[str, Any]) -> tuple[Result, str | None]:
    found = sorted({
        match.group(0)
        for text in _texts(item).values()
        # A phrase inside an allowed context ("ask when it is safe to be more active") is not generic advice.
        for match in _vague_pattern().finditer(_allowed_context_pattern().sub(" ", _normalise(text)))
    })
    if found:
        # Only the configured phrase is reported, never the surrounding text.
        return "fail", "uses " + ", ".join(f'"{phrase}"' for phrase in found)
    return "pass", None


def check_too_long(item: dict[str, Any]) -> tuple[Result, str | None]:
    limits = word_limits()
    over = []
    for field, text in _texts(item).items():
        base = field.split("[", 1)[0]
        limit = limits.get(base)
        if limit is not None and text and _words(text) > limit:
            over.append(f"{field} ({_words(text)}>{limit})")
    if over:
        return "fail", "over the word limit: " + ", ".join(over)
    return "pass", None


def activity_groups(text: str) -> set[str]:
    normalised = _normalise(text)
    return {group for group, pattern in _activity_patterns().items() if pattern.search(normalised)}


def check_goal_mismatch(item: dict[str, Any]) -> tuple[Result, str | None]:
    """The goal and the first step should be about the same activity.

    Words are grouped (walking, shoes and stairs are all "aerobic"), so a preparation step for the same activity
    ("put your walking shoes by the door") passes. A step naming no group ("set a phone reminder") passes too.
    """
    target_groups = activity_groups(_target(item))
    if not target_groups:
        return "not_applicable", None
    step_groups = activity_groups(item.get("next_step") or "")
    if not step_groups or target_groups & step_groups:
        return "pass", None
    return "fail", f"goal is about {'/'.join(sorted(target_groups))}, first step about {'/'.join(sorted(step_groups))}"


def score_item(item: dict[str, Any], terms: list[str]) -> dict[str, Any]:
    """{"checks": {code: result}, "details": {code: why}} for one item. The doctor's own items are not scored."""
    if item.get("source") == "doctor" or item.get("locked"):
        return {"checks": {code: "not_applicable" for code in CHECKS}, "details": {}}
    results = {
        "no_personal_value": check_personal_value(item, terms),
        "no_local_food": check_local_food(item),
        "vague": check_vague(item),
        "too_long": check_too_long(item),
        "goal_mismatch": check_goal_mismatch(item),
    }
    return {
        "checks": {code: result for code, (result, _) in results.items()},
        "details": {code: detail for code, (result, detail) in results.items() if result == "fail" and detail},
    }


# ---------- plan measures ----------


def _covered_keys(item: dict[str, Any]) -> set[str]:
    return {str(item.get("factor_key") or "general"), *(str(key) for key in item.get("also_covers") or [])}


def driver_coverage(items: list[dict[str, Any]], assessment: dict[str, Any], excluded: Any = ()) -> dict[str, Any]:
    """Share of the model's risk drivers (SHAP or score card) with at least one action (also_covers counts).
    Drivers the doctor asked to leave out (`excluded`) are not expected, so they are not counted."""
    drivers = [key for key in shap_drivers(assessment) if key not in set(excluded or ())]
    covered_keys = set().union(*(_covered_keys(item) for item in items)) if items else set()
    covered = [key for key in drivers if key in covered_keys]
    return {
        "covered": len(covered),
        "total": len(drivers),
        "rate": round(len(covered) / len(drivers), 3) if drivers else None,
        "missing": [key for key in drivers if key not in covered_keys],
    }


def barrier_coverage(items: list[dict[str, Any]], preferences: dict[str, Any] | None) -> dict[str, Any]:
    """Share of the barriers the patient picked that some action says it helps with."""
    chosen = list(dict.fromkeys((preferences or {}).get("main_barriers") or []))
    tagged = {barrier for item in items for barrier in item.get("helps_with") or []}
    covered = [barrier for barrier in chosen if barrier in tagged]
    return {
        "covered": len(covered),
        "total": len(chosen),
        "rate": round(len(covered) / len(chosen), 3) if chosen else None,
        "missing": [barrier for barrier in chosen if barrier not in tagged],
    }


def pillar_coverage(items: list[dict[str, Any]], constraints: dict[str, Any] | None) -> dict[str, Any]:
    """Share of the open pillars (exercise is closed when it is not allowed) with at least one action."""
    exercise = (constraints or {}).get("exercise") or {}
    open_pillars = [pillar for pillar in PILLARS if not (pillar == "exercise" and exercise.get("allowed") is False)]
    present = {item.get("pillar") for item in items}
    covered = [pillar for pillar in open_pillars if pillar in present]
    return {
        "covered": len(covered),
        "total": len(open_pillars),
        "rate": round(len(covered) / len(open_pillars), 3) if open_pillars else None,
        "missing": [pillar for pillar in open_pillars if pillar not in present],
    }


def ai_writable(item: dict[str, Any]) -> bool:
    """Items the AI may write: not the doctor's (locked) items, the medicine habit, or the urgent-BP and
    activity-safety items. One rule for the planner (action_plan_planner) and ai_share."""
    return (
        not item.get("locked")
        and item.get("source") != "doctor"
        and item.get("template_id") not in FIXED_TEMPLATE_IDS
        and str(item.get("factor_key") or "general") not in NOT_AI_WRITABLE_FACTOR_KEYS
    )


def ai_share(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Share of items written by the AI, over all items and over the items the AI may write."""
    ai_items = sum(1 for item in items if item.get("source") == "ai")
    writable = sum(1 for item in items if ai_writable(item))
    return {
        "ai_items": ai_items,
        "items": len(items),
        "share": round(ai_items / len(items), 3) if items else None,
        "ai_writable_items": writable,
        "share_of_writable": round(ai_items / writable, 3) if writable else None,
        "note": "share_of_writable leaves out the doctor's locked items, the medicine habit and the bp_urgent and activity_safety items",
    }


def score_plan(
    items: list[dict[str, Any]],
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None,
    constraints: dict[str, Any] | None,
) -> dict[str, Any]:
    """Usefulness of a whole plan. `items` carry factor_key, pillar, source, locked, helps_with and the goal's
    target (as `target` or `goal.target`). Returns codes and counts only."""
    scored = []
    summary = {code: {"pass": 0, "fail": 0, "not_applicable": 0} for code in CHECKS}
    ai_summary = {code: {"pass": 0, "fail": 0, "not_applicable": 0} for code in CHECKS}
    for index, item in enumerate(items):
        factor_key = str(item.get("factor_key") or "general")
        result = score_item(item, personal_terms(factor_key, assessment, assessment_input))
        for code, outcome in result["checks"].items():
            summary[code][outcome] += 1
            if item.get("source") == "ai":
                ai_summary[code][outcome] += 1
        scored.append({
            "index": index,
            "factor_key": factor_key,
            "pillar": item.get("pillar"),
            "source": item.get("source") or "ai",
            **result,
        })
    applicable = sum(counts["pass"] + counts["fail"] for counts in summary.values())
    passed = sum(counts["pass"] for counts in summary.values())
    return {
        "version": 1,
        "items": scored,
        "summary": summary,
        "ai_summary": ai_summary,
        "pass_rate": round(passed / applicable, 3) if applicable else None,
        "items_passing_all": sum(1 for entry in scored if "fail" not in entry["checks"].values()),
        "driver_coverage": driver_coverage(items, assessment, ((constraints or {}).get("doctor") or {}).get("topics_exclude")),
        "barrier_coverage": barrier_coverage(items, preferences),
        "pillar_coverage": pillar_coverage(items, constraints),
        "ai_share": ai_share(items),
    }
