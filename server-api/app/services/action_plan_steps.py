"""Vary only the first steps on an eligible "New plan" (ACTION_PLAN_V2_ENABLED). Design:
docs/action-plan-generator-architecture.md §4.5 (Commit 6).

The goals are already frozen (action_plan_reuse). This sends the machine-written goals and the few limits a first
step must respect in at most one AI request, checks every suggestion on its own, and keeps the saved step whenever a
suggestion is missing, unsafe, unrelated, repeated or the AI is unavailable. Nothing else on a card can change.
Never sent: ids, the doctor's items or words, foods the doctor ruled out (checked here instead), or a goal or saved
step that states a measurement or condition (an earlier AI answer may have quoted one): that action keeps its step.
"""

import re
import sys
from collections import Counter
from collections.abc import Callable
from typing import Any

from app.services import action_plan_ai_service, action_plan_duplicates, action_plan_quality
from app.services.action_plan_allocation import PACKING
from app.services.action_plan_goals import WEEK_ORDER
from app.services.action_plan_grounding import _WORDS, Allowlist, claims, number_errors
from app.services.action_plan_limited_items import encourages_limited_item
from app.services.action_plan_usefulness import activity_groups, ai_writable, check_goal_mismatch, check_vague

_WITHIN = re.compile(r"\bwithin\b", re.IGNORECASE)
# A repeating schedule. The card already shows the goal's days, so a first step must not state one of its own.
_PERIOD = (r"(?:day|weekday|weekend|week|fortnight|month|hour|morning|afternoon|evening|night|noon|meal|breakfast|lunch|dinner|"
           + "|".join(WEEK_ORDER) + ")")
_RECURRING = re.compile(
    rf"\b(?:(?:every|each)(?: (?:single|other|second|third|alternate|few|\w+ing))? (?:\d+ )?{_PERIOD}s?|alternate (?:week)?days|most (?:week)?days|"
    r"daily|nightly|weekly|hourly|weekdays|weekends|" + "|".join(f"{day}s" for day in WEEK_ORDER)
    + rf"|(?:{'|'.join(WEEK_ORDER)}) (?:to|through|until|till) (?:{'|'.join(WEEK_ORDER)})|(?:all|whole|entire) (?:day|week)|"
    r"throughout the (?:day|week)|twice|thrice|\w+ times|once (?:a|per|every|each) \w+)\b", re.IGNORECASE)
_DAILY = re.compile(r"\b(?:daily|(?:every|each) (?:single )?day)\b", re.IGNORECASE)
_WEEKEND = re.compile(r"\bweekend\b", re.IGNORECASE)
# "five 10-minute walks", "4 easy 5-minute walks": the count before a sized activity (the number check reads only the size).
_COUNT = re.compile(r"\b(\d+|" + "|".join(_WORDS) + r")(?: [a-z]+)? \d+[- ]min", re.IGNORECASE)
_DAY = re.compile(r"\b(" + "|".join(WEEK_ORDER) + r")s?\b", re.IGNORECASE)
_DUTY_PHRASES = frozenset(combination.phrase for combination in PACKING)


def skip_reason(item: dict[str, Any]) -> str | None:
    """Why this action's first step is never varied, or None when it is eligible."""
    if item.get("locked") or item.get("source") == "doctor":
        return "doctor"
    if item.get("template_id") or not ai_writable(item):
        return "safety"  # urgent blood pressure, activity safety, fixed templates
    if item.get("factor_key") == "high_risk":
        return "check_up"
    if any(_WITHIN.search(str(item.get(field) or "")) for field in ("timeframe", "next_step", "target")):
        return "time_critical"
    if _DUTY_PHRASES & set(item.get("specific_examples") or []):
        return "fixed_checklist"
    return None


# Words that state the patient's condition, amounts or age rather than an action ("track your blood pressure" is fine).
_HEALTH_DETAIL = re.compile(
    r"\b(?:diabet\w+|prediabet\w+|hypertensi\w+|obes\w+|overweight|diagnos\w+|"
    r"(?:high|higher|raised|elevated|borderline) (?:blood pressure|bp|cholesterol|blood sugar|glucose|bmi|risk|estimated risk)|"
    r"(?:blood pressure|bp|cholesterol|blood sugar|glucose|bmi|risk) (?:is|was|of|reading of|level of|at)|"
    r"you (?:smoke|drink|weigh|are|have)|aged?|years? old|year-old)\b", re.IGNORECASE)


def has_sensitive_content(text: str) -> bool:
    """The text states a health measurement or condition. Conservative: only recognised action amounts ("10-minute",
    "2 readings") pass, so a clinical unit, a guideline threshold or a number without a known unit all count."""
    return bool(_HEALTH_DETAIL.search(text)) or any(kind != "action" or not quantity.unit for quantity, kind in claims(text))


def _tokens(text: str) -> set[str]:
    return {token for token in action_plan_duplicates._tokens(text) if token not in action_plan_duplicates.STOPWORDS}


def _states_another_schedule(item: dict[str, Any], step: str) -> bool:
    """The step repeats on a schedule of its own. Allowed: words the goal itself uses ("every 30 minutes"), and
    "every day" when the goal is 7 times a week."""
    target = item["target"].lower()
    for match in _RECURRING.finditer(step):
        daily = int(item["sessions_per_week"]) == 7 and _DAILY.fullmatch(match[0])
        if not daily and match[0].lower() not in target:
            return True
    return False


def _step_issues(
    item: dict[str, Any],
    step: str,
    allowed: Allowlist,
    others: list[dict[str, Any]],
    review: Callable[[dict[str, Any], list[dict[str, Any]]], list[action_plan_quality.Issue]],
) -> str | None:
    """The first reason `step` can't replace this action's saved step, or None. `others`: every other action, both as
    saved and with the steps already accepted."""
    candidate = {**item, "next_step": step}
    # Only problems the new step introduces: the rest of the card was validated before reuse.
    known = {(issue.code, issue.detail) for issue in review(item, others)}
    for issue in review(candidate, others):
        if (issue.code, issue.detail) not in known:
            return issue.code
    if number_errors(step, allowed):
        return "goal_amount_mismatch"
    counts = {int(_WORDS.get(count.lower(), count)) for count in _COUNT.findall(step)}
    if not counts <= {1, int(item["sessions_per_week"])}:
        return "goal_amount_mismatch"
    if _states_another_schedule(item, step):
        return "goal_frequency_mismatch"
    days = {day.lower() for day in _DAY.findall(step)}
    if item["suggested_days"] and (not days <= set(item["suggested_days"])
                                   or _WEEKEND.search(step) and not {"saturday", "sunday"} & set(item["suggested_days"])):
        return "goal_days_mismatch"
    if check_goal_mismatch(candidate)[0] == "fail":
        return "goal_activity_mismatch"
    if check_vague({"next_step": step})[0] == "fail":
        return "vague"
    old, new = (action_plan_duplicates.signature({"next_step": text}) for text in (item["next_step"], step))
    goal = action_plan_duplicates.signature({"next_step": f"{item['title']} {item['target']}"})
    for direction, opposite in (("less", "more"), ("more", "less")):
        before = old.direction | goal.direction
        if direction in new.direction and opposite in before and direction not in before:
            return "opposite_direction"
    if encourages_limited_item(step):
        return "encourages_limited_item"
    # A step must be about its goal: the same kind of activity, or a shared meaningful word.
    context = f"{item['title']} {item['target']} {item['next_step']}"
    if not activity_groups(step) & activity_groups(context) and not _tokens(step) & _tokens(context):
        return "unrelated_to_goal"
    if any(_tokens(step) == _tokens(other["next_step"]) for other in others):
        return "duplicate_action"
    return None


def vary_first_steps(
    items: list[dict[str, Any]],
    preferences: dict[str, Any] | None,
    constraints: Any,
    allowed_for: Callable[[dict[str, Any]], Allowlist],
    review: Callable[[dict[str, Any], list[dict[str, Any]]], list[action_plan_quality.Issue]],
    plan_problem: Callable[[list[dict[str, Any]]], str | None],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """(the items, some with a new `next_step`, and the outcome counts saved with the plan).

    `plan_problem` checks the whole plan; any problem restores every saved step. Counts and codes only: rejected
    text is never kept or logged.
    """
    skipped: Counter[str] = Counter()
    eligible: dict[str, int] = {}
    for index, item in enumerate(items):
        reason = skip_reason(item)
        if reason:
            skipped[reason] += 1
        elif any(has_sensitive_content(str(item[field])) for field in ("target", "next_step")):
            skipped["sensitive_content"] += 1
        elif len(eligible) >= len(action_plan_ai_service.SLOT_IDS):
            skipped["over_request_limit"] += 1
        else:
            eligible[action_plan_ai_service.SLOT_IDS[len(eligible)]] = index

    outcomes: dict[int, str] = {}
    varied = list(items)
    report: dict[str, Any] = {"mode": "first_steps", "requests": 0}
    if eligible:
        slots = [{
            "slot_id": slot_id,
            "pillar": items[index]["pillar"],
            "goal": {field: items[index][field] for field in ("target", "sessions_per_week", "suggested_days")},
            "current_step": items[index]["next_step"],
        } for slot_id, index in eligible.items()]
        suggestions: dict[str, str] = {}
        failures: dict[str, str] = {}
        with action_plan_ai_service.single_request() as cap:
            try:
                suggestions, failures = action_plan_ai_service.generate_ai_first_steps(slots, preferences, constraints)
            except action_plan_ai_service.AICacheMiss:
                raise  # replay-only evaluation: stop, never report a miss as a fallback
            except Exception as error:
                # The type only: a provider message can repeat the request.
                print(f"[action-plan] first_steps_unavailable reason={type(error).__name__}", file=sys.stderr, flush=True)
                failures = dict.fromkeys(eligible, "ai_unavailable")
        report["requests"] = cap.sent
        report.update(action_plan_ai_service.first_steps_settings())
        for slot_id, index in eligible.items():
            if slot_id not in suggestions:
                outcomes[index] = failures.get(slot_id, "missing")
                continue
            item = items[index]
            step = action_plan_quality.strip_refs({"next_step": suggestions[slot_id]})[0]["next_step"].strip()
            if not step:
                outcomes[index] = "invalid_entry"
            elif _tokens(step) == _tokens(item["next_step"]):
                outcomes[index] = "unchanged"  # a safe answer, but not a variation
            else:
                others = [other for position, other in enumerate(items) if position != index]
                others += [varied[position] for position, outcome in outcomes.items() if outcome == "accepted"]
                problem = _step_issues(item, step, allowed_for(item), others, review)
                outcomes[index] = problem or "accepted"
                if problem is None:
                    varied[index] = {**item, "next_step": step, "step_source": "ai"}
        if "accepted" in outcomes.values() and plan_problem(varied):
            varied = list(items)
            outcomes = {index: "plan_check_failed" if outcome == "accepted" else outcome for index, outcome in outcomes.items()}

    counts = Counter(outcomes.values())
    accepted, unchanged = counts.pop("accepted", 0), counts.pop("unchanged", 0)
    fallback = sum(counts.values())
    report.update(
        eligible=len(eligible), accepted=accepted, unchanged=unchanged, fallback=fallback,
        fallback_reasons=dict(counts), skipped=dict(skipped),
        # No eligible steps: undefined, not zero.
        fallback_rate=round(fallback / len(eligible), 3) if eligible else None,
    )
    return varied, report
