"""V2 plan allocation (ACTION_PLAN_V2_ENABLED): reserve the plan's duties before optional variety.

Design: docs/action-plan-generator-architecture.md §4.2 (Commit 3a). Pure: no model, retrieval or storage calls.

1. Keep the doctor's locked items, then reserve every required duty (urgent BP, check-up, activity question,
   home BP, smoking support, the doctor's "include" topics), then one item per open pillar.
2. Over the cap (3 when starting small, else the plan maximum)? Pack approved duties into a host as a fixed
   checklist phrase (`PACKING`). Still over: the plan cannot be built safely (`PlanUnbuildable`). Here the cap
   counts only the actions chosen by this module: the doctor's locked items are always kept and never cause a
   refusal (owner decision 2026-12-21).
3. Fill the free places, unserved factors first, then by rank, until the whole plan (locks included) reaches the
   cap: locks never push out a duty, but they do take the places of optional variety. An optional action that is
   the same as one already chosen (action_plan_duplicates) is skipped.
4. A risk driver no action covers joins a compatible action with a fixed phrase and an `also_covers` tag
   (`MERGES`), at most two tags per action. A tag alone never counts: the phrase is what the patient sees.

Every combination has a rule id and a fixed phrase, so `allocation_audit` can show from the saved examples which
duty each action carries.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.services.action_plan_duplicates import same_action
from app.services.action_plan_pillars import PILLARS, Pillar, candidate_pool

# Returned by the API as-is (HTTP 409); the reason stays in the server log only.
UNBUILDABLE_MESSAGE = "We could not safely build a plan with these instructions. Please contact your care team."
START_SMALL_CAP = 3
MAX_ALSO_COVERS = 2
# Never carry another duty or driver: urgent BP, the missing-values task, and a medicine card from an older plan.
NEVER_HOSTS = frozenset({"bp_urgent", "medicine_adherence", "missing_inputs"})
# Required habits, reserved in this order before any optional action. No medicine card is ever generated.
DUTY_ORDER = ("bp_urgent", "high_risk", "activity_safety", "blood_pressure", "smoking")

ACTIVITY_QUESTION = "Ask your doctor which activities are safe for you"
BP_LOG = "Log home BP readings to bring to your visit"
QUIT_SUPPORT = "Ask the clinic for help quitting smoking"
ALCOHOL_FREE_DAYS = "Ask for help planning alcohol-free days"


class PlanUnbuildable(Exception):
    """No plan fits the duties, locks and limits. Nothing is saved; the API answers 409."""


@dataclass(frozen=True)
class Combination:
    rule_id: str
    duty: str  # the factor key the phrase serves
    host_keys: tuple[str, ...] | None  # host factor keys in preference order; None = any eligible host
    host_pillar: Pillar
    phrase: str
    tag: str  # "always": add duty to also_covers; "if_uncovered": only when nothing else covers it; "never"
    short_only: bool = False  # only under the start-small cap


# A reserved duty folded into another action when the plan is over its cap (tried in this order).
PACKING = (
    Combination("visit_activity_question", "activity_safety", ("high_risk", "blood_pressure", "smoking"), "habits",
                ACTIVITY_QUESTION, "never"),
    Combination("visit_bp_log", "blood_pressure", ("high_risk",), "habits", BP_LOG, "if_uncovered"),
    Combination("visit_quit_support", "smoking", ("high_risk",), "habits", QUIT_SUPPORT, "always", short_only=True),
    Combination("bp_habit_quit_support", "smoking", ("blood_pressure",), "habits", QUIT_SUPPORT, "always", short_only=True),
)
# A risk driver no action covers, joined to a compatible action (first rule that fits wins).
MERGES = (
    Combination("visit_alcohol_free_days", "alcohol", ("high_risk",), "habits", ALCOHOL_FREE_DAYS, "always", short_only=True),
    Combination("smoking_trigger_alcohol_free", "alcohol", ("smoking",), "habits",
                "Plan an alcohol-free day around a smoking trigger", "always"),
    Combination("visit_quit_support", "smoking", ("high_risk",), "habits", QUIT_SUPPORT, "always", short_only=True),
    Combination("diet_less_salt", "blood_pressure", None, "diet", "Ask for less salt with your meal", "always"),
    Combination("diet_fibre", "cholesterol", None, "diet", "Choose a fibre-rich whole grain with your meal", "always"),
    Combination("diet_unsweetened_drink", "glucose", None, "diet", "Choose an unsweetened drink with your meal", "always"),
    Combination("diet_smaller_portion", "weight", None, "diet", "Choose a smaller portion with your meal", "always"),
    Combination("walk_after_meal", "activity", None, "exercise", "Plan a short walk after a meal", "always"),
)


# Combination phrases lead a host's examples in this order, so packing twice gives the same card.
PHRASE_ORDER = tuple(dict.fromkeys(combination.phrase for combination in (*PACKING, *MERGES)))


def allocate(
    items: list[dict[str, Any]],
    rank: dict[str, int],
    *,
    start_small: bool,
    max_items: int,
    required: list[str],
    included: list[str],
    closed_pillars: set[str],
    top_up: Callable[[Pillar], dict[str, Any] | None],
    drivers: list[str],
    text_allowed: Callable[[str], bool] = lambda text: True,
    standalone: str | None = None,
) -> list[dict[str, Any]]:
    """The plan's items: duties and locks first, at most the cap, every driver covered where a rule allows.

    `drivers`: the risk drivers the plan should cover, most important first. `text_allowed`: False for a phrase
    the doctor's food limits block. `standalone`: a duty that is always its own card, even one over the cap. Raises PlanUnbuildable when the duties, locks and open pillars cannot fit.
    """
    cap = START_SMALL_CAP if start_small else max_items
    pool = candidate_pool(items, closed_pillars, top_up)
    position = {id(item): index for index, item in enumerate(pool)}

    def order(item: dict[str, Any]) -> tuple[int, int]:
        return (rank.get(item["factor_key"], len(rank)), position[id(item)])

    ranked = sorted(pool, key=order)
    selected = [item for item in ranked if item.get("locked")]
    folded: set[str] = set()  # duties carried as a phrase by another action

    def chosen(item: dict[str, Any]) -> bool:
        return any(item is other for other in selected)

    def serves(item: dict[str, Any], key: str, pillar: str | None) -> bool:
        return item["factor_key"] == key and (pillar is None or item["pillar"] == pillar)

    duties = [(key, "habits") for key in DUTY_ORDER if key in required]
    duties += [(key, "habits") for key in required if key not in DUTY_ORDER]
    duties += [(key, None) for key in included if key not in required]
    for key, pillar in duties:
        if any(serves(item, key, pillar) for item in selected):
            continue  # a locked item already plays this role
        candidate = next((item for item in ranked if not chosen(item) and serves(item, key, pillar)), None)
        if candidate is None:
            raise PlanUnbuildable(f"no action for the required {key}")
        selected.append(candidate)
    open_pillars = [pillar for pillar in PILLARS if pillar not in closed_pillars]
    for pillar in open_pillars:
        if not any(item["pillar"] == pillar for item in selected):
            candidate = next((item for item in ranked if not chosen(item) and item["pillar"] == pillar), None)
            if candidate is not None:
                selected.append(candidate)

    def machine_count() -> int:
        return sum(1 for item in selected if not item.get("locked"))

    for combination in PACKING:
        if machine_count() <= cap:
            break
        if combination.short_only and not start_small:
            continue
        duty = next((item for item in selected if not item.get("locked") and serves(item, combination.duty, "habits")), None)
        if duty is None or combination.duty in included or combination.duty == standalone:
            continue  # the doctor asked for this topic as its own action
        if _embed_in_host(selected, combination, text_allowed, exclude=duty):
            selected = [item for item in selected if item is not duty]
            folded.add(combination.duty)
    if machine_count() > cap + (standalone in required):
        raise PlanUnbuildable(f"{machine_count()} required actions do not fit {cap} places")

    def covered(key: str) -> bool:
        return key in folded or any(key == item["factor_key"] or key in (item.get("also_covers") or []) for item in selected)

    # Free places: actions for factors nothing covers yet first, then the rest by rank.
    for item in sorted(ranked, key=lambda item: covered(item["factor_key"])):
        if len(selected) >= cap:
            break
        if chosen(item) or item["factor_key"] in folded:
            continue
        if any(same_action(item, other) for other in selected):
            continue  # the same action in other words (two walking cards): its driver is merged below instead
        selected.append(item)

    for driver in drivers:
        if covered(driver):
            continue
        for combination in MERGES:
            if combination.duty != driver or (combination.short_only and not start_small):
                continue
            if _embed_in_host(selected, combination, text_allowed):
                break
    return sorted(selected, key=order)


def _embed_in_host(
    selected: list[dict[str, Any]],
    combination: Combination,
    text_allowed: Callable[[str], bool],
    exclude: dict[str, Any] | None = None,
) -> bool:
    """Put the combination's phrase first in a host's examples (and tag it). False if no host fits."""
    if not text_allowed(combination.phrase):
        return False
    for host in _hosts(selected, combination, exclude):
        tags = list(host.get("also_covers") or [])
        others = [item for item in selected if item is not host and item is not exclude]
        tag = combination.tag == "always" or (
            combination.tag == "if_uncovered" and not any(combination.duty == item["factor_key"] for item in others)
        )
        if tag and combination.duty not in tags:
            if len(tags) >= MAX_ALSO_COVERS:
                continue
            tags.append(combination.duty)
        examples = [example for example in host.get("specific_examples") or [] if example != combination.phrase]
        phrases = [phrase for phrase in PHRASE_ORDER if phrase == combination.phrase or phrase in examples]
        host["specific_examples"] = [*phrases, *(example for example in examples if example not in phrases)][:4]
        host["also_covers"] = tags
        return True
    return False


def _hosts(selected: list[dict[str, Any]], combination: Combination, exclude: dict[str, Any] | None) -> list[dict[str, Any]]:
    eligible = [
        item for item in selected
        if item is not exclude and not item.get("locked") and not item.get("template_id")
        and item["factor_key"] not in NEVER_HOSTS and item["pillar"] == combination.host_pillar
    ]
    if combination.host_keys is None:
        return [item for item in eligible if item["factor_key"] != "high_risk"]
    return [item for key in combination.host_keys for item in eligible if item["factor_key"] == key]


def carry_embedded(current: dict[str, Any], alternative: dict[str, Any], also_covers: list[str]) -> None:
    """A swap keeps the duties the replaced action carried: its checklist phrases (first) and its tags."""
    phrases = {combination.phrase for combination in (*PACKING, *MERGES)}
    carried = [example for example in current.get("specific_examples") or [] if example in phrases]
    examples = [example for example in alternative.get("specific_examples") or [] if example not in carried]
    alternative["specific_examples"] = [*carried, *examples][:4]
    alternative["also_covers"] = list(dict.fromkeys(also_covers))[:MAX_ALSO_COVERS]


def allocation_audit(items: list[dict[str, Any]], drivers: list[str]) -> dict[str, Any]:
    """Which duty each action carries, read from the saved examples (rule ids), and the drivers left uncovered."""
    embedded = []
    for index, item in enumerate(items):
        examples = item.get("specific_examples") or []
        for combination in (*PACKING, *MERGES):
            if combination.phrase in examples and (combination.host_keys is None or item["factor_key"] in combination.host_keys):
                if combination.host_pillar == item.get("pillar"):
                    embedded.append({"item": index, "rule": combination.rule_id, "duty": combination.duty})
    keys = {key for item in items for key in [item.get("factor_key"), *(item.get("also_covers") or [])]}
    unique = {(entry["item"], entry["duty"]): entry for entry in embedded}
    return {"embedded": list(unique.values()), "missed_drivers": [driver for driver in drivers if driver not in keys]}


# What a card must say to count for a merged driver when it carries no combination phrase (V2 check on AI text).
DRIVER_WORDS = {
    "smoking": ("smok", "cigarette", "quit"),
    "alcohol": ("alcohol", "drink"),
    "blood_pressure": ("blood pressure", "bp", "salt", "kuah", "kicap"),
    "cholesterol": ("cholesterol", "saturated", "fibre", "fiber", "whole grain", "wholegrain", "oats", "santan", "fried"),
    "glucose": ("sugar", "sweet", "kurang manis", "kosong", "glucose"),
    "weight": ("weight", "portion", "bmi"),
    "activity": ("walk", "active", "activity", "move", "stairs"),
}


def unsupported_merges(item: dict[str, Any]) -> list[str]:
    """Merged drivers (also_covers) the card's text never addresses: neither a combination phrase for the driver
    nor a word about it in the title, reason, first step or examples. A tag alone never counts."""
    examples = item.get("specific_examples") or []
    text = " ".join([str(item.get(field) or "") for field in ("title", "reason", "next_step")] + [str(e) for e in examples]).lower()
    missing = []
    for driver in item.get("also_covers") or []:
        phrases = [c.phrase for c in (*PACKING, *MERGES) if c.duty == driver]
        words = DRIVER_WORDS.get(driver, (driver.replace("_", " "),))
        if not any(phrase in examples for phrase in phrases) and not any(
            re.search(rf"(?<![\w-]){re.escape(word)}", text) for word in words
        ):
            missing.append(driver)
    return missing
