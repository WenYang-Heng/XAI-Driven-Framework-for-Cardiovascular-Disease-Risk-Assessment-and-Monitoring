import re
import sys
from dataclasses import asdict
from datetime import date
from typing import Any

from app.models import ActionPlanItemPayload, ActionPlanPayload, ActionPlanPreferences
from app.services import (
    action_plan_ai_service,
    action_plan_directives,
    action_plan_fallback_service,
    action_plan_goals,
    action_plan_quality,
    action_plan_usefulness,
    storage,
)
from app.services.action_plan_constraints import PlanConstraints, build_constraints, rules
from app.services.action_plan_factors import DOCTOR_FOLLOW_UP_KEY, ordered_factors, shap_drivers, without_excluded
from app.services.action_plan_lifestyle import lifestyle_topics
from app.services.action_plan_pillars import Pillar, allowed_pillars, compose_plan, default_pillar, resolve_pillar

GOAL_FIELDS = ("target", "sessions_per_week", "suggested_days")


def _today() -> date:
    """Server's current date (tests can replace this)."""
    return date.today()


class ActionPlanNotFound(ValueError):
    pass


class ActionPlanConflict(ValueError):
    pass


class ActionPlanForbidden(ValueError):
    """The patient may not change this item (it is locked by their doctor)."""


def get_action_plan_for_assessment(assessment_id: str, user_id: str) -> dict[str, Any] | None:
    plan = storage.get_action_plan_for_assessment(assessment_id, user_id)
    return _decorate(plan) if plan else None


async def generate_action_plan(
    assessment_id: str,
    user_id: str,
    regenerate: bool = False,
    preferences: dict[str, Any] | None = None,
) -> dict[str, Any]:
    assessment_bundle = storage.get_patient_assessment_with_input(assessment_id, user_id)
    if not assessment_bundle:
        raise ActionPlanNotFound("Assessment not found for this user")

    if not regenerate:
        existing = get_action_plan_for_assessment(assessment_id, user_id)
        if existing:
            return existing

    assessment, assessment_input = assessment_bundle
    directive, directive_row = action_plan_directives.load_directive(user_id)
    assessment_input = _with_doctor_follow_up(assessment_input, directive)
    constraints = _constraints_for(assessment, assessment_input, preferences, directive)
    # The doctor's locked items carry over from the previous plan for this assessment.
    previous = storage.get_action_plan_for_assessment(assessment_id, user_id)
    carried = [_carry_over(item) for item in _decorate(previous, with_review=False)["items"] if item.get("locked")] if previous else []
    generated_by = "ai_assisted"
    ai_model: str | None = action_plan_ai_service.action_plan_model()
    metadata: dict[str, Any] = {
        "fallback_used": False,
        "assessment_confidence": assessment.get("confidence_level"),
        # Used for the reassessment reminder (interval by risk tier in the rules file).
        "risk_category": assessment.get("risk_category"),
        # Reproducibility: which prompt and settings produced the AI items (overwritten below if the AI fails).
        **action_plan_ai_service.generation_settings(),
        "preferences": preferences,
        # Factors the model's SHAP explanation says raise the estimate, used to order and label items.
        "drivers": {key: asdict(driver) for key, driver in shap_drivers(assessment).items()},
        # Limits decided by rules before the AI ran (see config/action_plan_rules.yaml).
        "constraints": constraints.model_dump(),
        # The doctor's standing instructions exactly as they were when this plan was made (audit).
        "care_directive": action_plan_directives.snapshot(directive_row),
    }

    with action_plan_ai_service.track_usage() as ai_usage:
        try:
            plan, numbers_allowed = action_plan_ai_service.generate_ai_action_plan(
                assessment, assessment_input, preferences, constraints
            )
            items, quality = _quality_review(
                [item.model_dump() for item in plan.items], numbers_allowed, assessment, assessment_input, preferences, constraints
            )
            plan = plan.model_copy(update={"items": [ActionPlanItemPayload(**item) for item in items]})
        except action_plan_ai_service.AICacheMiss:
            raise  # replay-only evaluation: stop instead of quietly using templates
        except Exception as error:
            print(f"[action-plan] ai_unavailable reason={type(error).__name__}: {error}", file=sys.stderr, flush=True)
            generated_by = "rule_based"
            ai_model = None
            metadata = {**metadata, "fallback_used": True, "fallback_reason": str(error), "ai_model": None}
            plan = action_plan_fallback_service.generate_fallback_plan(assessment, assessment_input, preferences, constraints)
            # Templates are written and cited by hand, so they are vetted rather than machine-checked.
            quality = {"checked": True, "method": "vetted_templates", "auto_fixed": 0, "replaced": []}
    metadata["quality"] = quality
    # Token counts only (no text): what this plan cost, for the evaluation and cost tracking.
    metadata["ai_usage"] = ai_usage.as_dict()

    normalised_plan = _normalise_plan(plan, assessment, assessment_input, preferences, constraints, carried).model_dump()
    # Score only: how specific and personal the final plan is (never changes it). Codes and counts, no text.
    metadata["quality"]["usefulness"] = action_plan_usefulness.score_plan(
        normalised_plan["items"], assessment, assessment_input, preferences, constraints.model_dump()
    )
    extras = [_pop_extras(item, _session_cap(item, preferences, constraints)) for item in normalised_plan["items"]]

    saved = await storage.save_action_plan(
        user_id=user_id,
        assessment=assessment,
        plan_payload=normalised_plan,
        generated_by=generated_by,
        ai_model=ai_model,
        generation_metadata=metadata,
    )

    # Per-item extras are keyed by item id (not position) so swapping or removing an item keeps them right.
    metadata["item_meta"] = {item["action_item_id"]: extra for item, extra in zip(saved["items"], extras)}
    storage.update_action_plan_metadata(saved["action_plan_id"], metadata)
    review_flags = constraints.doctor.review_flags if constraints.doctor else []
    if review_flags:
        # An acute safety rule overrode the doctor's instructions: back into the doctor's review queue.
        storage.request_plan_review(saved["action_plan_id"], review_flags)
        saved = {**saved, "review_requested_at": saved.get("review_requested_at") or storage._now(), "review_flags": review_flags}
    return _decorate({**saved, "generation_metadata": metadata})


async def swap_action_item(action_plan_id: str, action_item_id: str, user_id: str) -> dict[str, Any]:
    """Replace one item with an AI-written alternative for the same risk factor, checked for safety."""
    plan, item = _plan_and_item(action_plan_id, action_item_id, user_id)
    _check_unlocked(item)
    bundle = storage.get_patient_assessment_with_input(plan.get("assessment_id"), user_id)
    if not bundle:
        raise ActionPlanNotFound("The assessment for this plan no longer exists")
    assessment, assessment_input = bundle

    metadata = dict(plan.get("generation_metadata") or {})
    item_meta = dict(_item_meta(plan))
    meta = item_meta.get(action_item_id, {})
    factor_key = meta.get("factor_key", "general")
    if meta.get("template_id"):
        raise ActionPlanConflict("This action is fixed and can't be swapped. You can remove it instead.")
    current = {**item, "factor_key": factor_key, "pillar": meta.get("pillar") or default_pillar(factor_key)}
    other_titles = [other["title"] for other in plan["items"] if other["action_item_id"] != action_item_id]
    preferences = _saved_preferences(metadata)
    directive, _ = action_plan_directives.load_directive(user_id)
    assessment_input = _with_doctor_follow_up(assessment_input, directive)
    constraints = _constraints_for(assessment, assessment_input, preferences, directive)

    alternative: dict[str, Any] | None = None
    feedback: list[str] | None = None
    try:
        for _ in range(2):  # one retry, told what was wrong with the first attempt
            candidate, numbers_allowed = action_plan_ai_service.generate_ai_alternative_item(
                assessment, assessment_input, current, other_titles, preferences, feedback, constraints
            )
            cleaned, _ = action_plan_quality.strip_refs({**candidate.model_dump(), "pillar": current["pillar"]})
            issues = action_plan_quality.review_item(cleaned, numbers_allowed, constraints)
            if not issues:
                alternative = cleaned
                break
            feedback = action_plan_quality.describe(issues)
    except Exception as error:
        print(f"[action-plan] swap_unavailable reason={type(error).__name__}: {error}", file=sys.stderr, flush=True)
        raise RuntimeError("Swapping needs the AI service, which is unavailable right now. Please try again later.") from error
    if alternative is None:
        raise RuntimeError("We couldn't find a safe alternative for this action right now. Please try again.")

    alternative["specific_examples"] = [example for example in alternative["specific_examples"] if example.strip()][:4]
    # Keep the barriers the replaced action covered (the plan must still address every barrier).
    alternative["helps_with"] = list(dict.fromkeys([*(alternative.get("helps_with") or []), *(meta.get("helps_with") or [])]))
    action_plan_fallback_service.cover_barriers([alternative], _only_barriers(constraints, alternative["helps_with"]))
    alternative["status"] = "not_started"
    extras = _pop_extras(alternative, _session_cap({**alternative, "pillar": current["pillar"]}, preferences, constraints))
    storage.update_action_item(action_plan_id, action_item_id, alternative)

    item_meta[action_item_id] = {**extras, "factor_key": current["factor_key"], "pillar": current["pillar"]}
    metadata["item_meta"] = item_meta
    storage.update_action_plan_metadata(action_plan_id, metadata)
    _mark_modified_since_review(plan)
    return _decorate(storage.get_action_plan(action_plan_id, user_id) or plan)


def remove_action_item(action_plan_id: str, action_item_id: str, user_id: str) -> dict[str, Any]:
    plan, item = _plan_and_item(action_plan_id, action_item_id, user_id)
    _check_unlocked(item)
    if len(plan["items"]) <= 1:
        raise ActionPlanConflict("A plan needs at least one action. Swap it instead, or generate a new plan.")
    pillars = {str(item.get("action_item_id")): _item_pillar(plan, item) for item in plan["items"]}
    pillar = pillars.get(action_item_id)
    if list(pillars.values()).count(pillar) <= 1 and len(set(pillars.values())) > 1:
        raise ActionPlanConflict(f"This is your only {pillar} action. Swap it for another idea instead.")
    storage.delete_action_item(action_plan_id, action_item_id)

    metadata = dict(plan.get("generation_metadata") or {})
    item_meta = dict(_item_meta(plan))
    item_meta.pop(action_item_id, None)
    metadata["item_meta"] = item_meta
    metadata.pop("item_sources", None)  # positional citations would now be misaligned
    storage.update_action_plan_metadata(action_plan_id, metadata)
    _mark_modified_since_review(plan)
    return _decorate(storage.get_action_plan(action_plan_id, user_id) or plan)


def request_review(action_plan_id: str, user_id: str) -> dict[str, Any]:
    """"Ask my doctor to review": queue this plan for the patient's doctor (assigning one if needed).

    Idempotent: a plan already waiting keeps its first request time; a reviewed plan is queued again only if the
    patient changed it since the review.
    """
    from app.services import appointments

    plan = storage.get_action_plan(action_plan_id, user_id)
    if not plan:
        raise ActionPlanNotFound("Action plan not found")
    try:
        appointments.assign_doctor(user_id)
    except appointments.AppointmentError as error:
        raise ActionPlanConflict(error.message) from error
    status = plan.get("review_status") or "not_reviewed"
    waiting = status == "not_reviewed" and plan.get("review_requested_at")
    reviewed_unchanged = status != "not_reviewed" and not plan.get("modified_since_review")
    if not waiting and not reviewed_unchanged:
        storage.set_plan_review_state(action_plan_id, {"review_status": "not_reviewed"})
        storage.request_plan_review(action_plan_id, ["patient_request"])
    return _decorate(storage.get_action_plan(action_plan_id, user_id) or plan)


def _check_unlocked(item: dict[str, Any]) -> None:
    if item.get("locked"):
        raise ActionPlanForbidden("Your doctor set this action, so it can't be swapped or removed. Ask your doctor about changing it.")


def _mark_modified_since_review(plan: dict[str, Any]) -> None:
    """A patient change after a review: keep the review (and its snapshot), flag the plan as changed since."""
    if (plan.get("review_status") or "not_reviewed") != "not_reviewed" and not plan.get("modified_since_review"):
        storage.set_plan_review_state(plan["action_plan_id"], {"modified_since_review": True})


def _carry_over(item: dict[str, Any]) -> dict[str, Any]:
    """A decorated locked doctor item as an item payload for the new plan (same text, goal and pillar)."""
    goal = item.get("goal") or {}
    fields = ("title", "priority", "factor", "difficulty", "reason", "timeframe", "next_step", "barrier_plan", "measure")
    return {
        **{field: item.get(field) or "" for field in fields},
        "priority": item.get("priority") or "medium",
        "difficulty": item.get("difficulty") or "easy",
        "specific_examples": list(item.get("specific_examples") or []),
        "status": "not_started",
        "factor_key": item.get("factor_key") or "general",
        "pillar": item.get("pillar") or "habits",
        "target": goal.get("target") or item.get("title") or "",
        "sessions_per_week": int(goal.get("sessions_per_week") or 1),
        "suggested_days": list(goal.get("suggested_days") or []),
        "helps_with": list(item.get("helps_with") or []),
        "guideline_sources": [],
        "source": "doctor",
        "locked": True,
    }


def _quality_review(
    items: list[dict[str, Any]],
    numbers_allowed: set[str],
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None,
    constraints: PlanConstraints | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Check each AI item against the safety rules and the plan's constraints.

    Leaked refs and an invalid pillar are fixed automatically; anything else gets one AI rewrite with the
    problems as feedback, then a vetted template for the same factor and pillar.
    """
    report: dict[str, Any] = {
        "checked": True,
        "method": "rule_checks",
        "auto_fixed": 0,
        "replaced": [],
        "removed": [],
        # Per-check failure counts over the AI items checked (pass rate = 1 - failures / items_checked).
        "items_checked": 0,
        "issue_counts": {},
    }
    reviewed: list[dict[str, Any]] = []
    exercise_off = constraints is not None and not constraints.exercise.allowed
    for item in items:
        cleaned, changed = action_plan_quality.strip_refs(item)
        factor_key = cleaned.get("factor_key") or "general"
        if exercise_off and resolve_pillar(factor_key, cleaned.get("pillar")) == "exercise":
            # Very high blood pressure: exercise actions are dropped, not rewritten.
            report["removed"].append({"title": item.get("title"), "reason": "exercise_not_allowed"})
            continue
        if _is_activity_question(cleaned, factor_key, constraints):
            # A habits item asking a doctor about activity, filed under an exercise factor: relabel it.
            factor_key, changed = "activity_safety", True
            cleaned["factor_key"] = factor_key
        pillar = resolve_pillar(factor_key, cleaned.get("pillar"))
        changed |= pillar != cleaned.get("pillar")
        cleaned["pillar"] = pillar
        report["auto_fixed"] += int(changed)
        issues = action_plan_quality.review_item(cleaned, numbers_allowed, constraints)
        report["items_checked"] += 1
        for code in {issue.code for issue in issues}:
            report["issue_counts"][code] = report["issue_counts"].get(code, 0) + 1
        if issues and all(issue.fixable for issue in issues):
            # Only unsupported "Helps with" tags: drop them; cover_barriers re-assigns barriers with their tactic.
            cleaned["helps_with"] = []
            report["auto_fixed"] += int(not changed)
            issues = []
        if not issues:
            reviewed.append(cleaned)
            continue

        replacement: dict[str, Any] | None = None
        others = [other["title"] for other in items if other is not item]
        try:
            candidate, candidate_numbers = action_plan_ai_service.generate_ai_alternative_item(
                assessment, assessment_input, cleaned, others, preferences, action_plan_quality.describe(issues), constraints
            )
            candidate_clean, _ = action_plan_quality.strip_refs({**candidate.model_dump(), "pillar": pillar})
            if not action_plan_quality.review_item(candidate_clean, candidate_numbers, constraints):
                replacement = candidate_clean
        except action_plan_ai_service.AICacheMiss:
            raise
        except Exception as error:
            print(f"[action-plan] quality_rewrite_failed {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        how = "rewritten"
        if replacement is None:
            how = "template"
            replacement = action_plan_fallback_service.fallback_item_for(
                factor_key, pillar, assessment, assessment_input, preferences, constraints
            )
        report["replaced"].append({"title": item.get("title"), "issues": action_plan_quality.describe(issues), "with": how})
        reviewed.append(replacement)
    return reviewed, report


def _pop_extras(item: dict[str, Any], session_cap: int = 7) -> dict[str, Any]:
    """Fields kept in generation_metadata rather than action_items columns (the goal, pillar and citations)."""
    goal = action_plan_goals.tidy_goal(
        item.get("target") or item.get("title", ""),
        int(item.get("sessions_per_week") or 1),
        list(item.get("suggested_days") or []),
        session_cap,
    )
    for field in GOAL_FIELDS:
        item.pop(field, None)
    return {
        "guideline_sources": item.pop("guideline_sources", []),
        "factor_key": item.pop("factor_key", "general"),
        "pillar": item.pop("pillar", None),
        "goal": goal,
        "template_id": item.pop("template_id", None),
        "helps_with": list(item.pop("helps_with", None) or []),
    }


def _session_cap(item: dict[str, Any], preferences: dict[str, Any] | None, constraints: PlanConstraints | None) -> int:
    """At most 3 sessions when starting small; exercise also within the plan's exercise cap."""
    if item.get("template_id") == action_plan_fallback_service.MEDICINE_TEMPLATE_ID or item.get("locked"):
        return 7  # medicines are taken as prescribed, and the doctor's own items keep their schedule
    cap = 3 if (preferences or {}).get("readiness") == "start_small" else 7
    if constraints is not None and item.get("pillar") == "exercise":
        cap = min(cap, constraints.exercise.max_sessions_per_week)
    return cap


def _only_barriers(constraints: PlanConstraints, barriers: list[str]) -> PlanConstraints:
    return constraints.model_copy(update={"barriers": [tactic for tactic in constraints.barriers if tactic.barrier in barriers]})


def _plan_and_item(action_plan_id: str, action_item_id: str, user_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    plan = storage.get_action_plan(action_plan_id, user_id)
    if not plan:
        raise ActionPlanNotFound("Action plan not found")
    item = next((row for row in plan["items"] if str(row.get("action_item_id")) == action_item_id), None)
    if not item:
        raise ActionPlanNotFound("Action not found in this plan")
    return plan, item


def _constraints_for(
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None,
    directive: Any = None,
) -> PlanConstraints:
    factors = ordered_factors(assessment, assessment_input)
    constraints = build_constraints(assessment, assessment_input, [factor.key for factor in factors], preferences, directive)
    doctor = constraints.doctor
    if doctor is None or not doctor.topics_include:
        return constraints
    # The doctor's "include" only makes sure an item that already applies is in the plan: it never adds a factor
    # the patient doesn't have, or an activity the safety rules rule out (e.g. strength with high BP).
    applicable = {factor.key for factor in without_excluded(factors, constraints)}
    applicable |= {topic.key for topic in lifestyle_topics(assessment_input, preferences, constraints)}
    closed = set() if constraints.exercise.allowed else {"exercise"}
    effective = [
        key for key in doctor.topics_include
        if key in applicable and any(pillar not in closed for pillar in allowed_pillars(key))
    ]
    return constraints.model_copy(update={"doctor": doctor.model_copy(update={"topics_include": effective})})


def _with_doctor_follow_up(assessment_input: dict[str, Any], directive: Any) -> dict[str, Any]:
    """A copy of the inputs carrying the doctor's follow-up timing (read by bp_follow_up; never stored)."""
    timing = getattr(directive, "follow_up_timing", None)
    return {**assessment_input, DOCTOR_FOLLOW_UP_KEY: timing} if timing else assessment_input


ACTIVITY_QUESTION = "Ask your doctor which activities are safe for you"
_DOCTOR_WORDS = re.compile(r"\b(doctor|clinic|gp|healthcare provider|physician)\b", re.IGNORECASE)


def _is_activity_question(item: dict[str, Any], factor_key: str, constraints: PlanConstraints | None) -> bool:
    if constraints is None or "activity_safety" not in constraints.habits.required_factor_keys:
        return False
    if item.get("pillar") != "habits" or "habits" in allowed_pillars(factor_key):
        return False
    text = " ".join(str(item.get(field) or "") for field in ("title", "next_step", "reason"))
    return bool(_DOCTOR_WORDS.search(text))


def _ensure_activity_question(items: list[dict[str, Any]]) -> None:
    """Restricted exercise: the plan must ask a doctor about safe activity.

    The dedicated item does that; when a short plan has no room for it, the habits item (e.g. the high-risk
    check-up) carries the question as its first example instead.
    """
    if any(item.get("factor_key") == "activity_safety" for item in items):
        return
    habits = next((item for item in items if item.get("pillar") == "habits"), None)
    if habits is not None:
        examples = [example for example in habits.get("specific_examples") or [] if example != ACTIVITY_QUESTION]
        habits["specific_examples"] = [ACTIVITY_QUESTION, *examples][:4]


def _item_pillar(plan: dict[str, Any], item: dict[str, Any]) -> str:
    extra = _item_meta(plan).get(str(item.get("action_item_id")), {})
    return extra.get("pillar") or default_pillar(extra.get("factor_key", "general"))


def _saved_preferences(metadata: dict[str, Any]) -> dict[str, Any] | None:
    """A plan's saved questionnaire answers in the current format (older plans used single choices)."""
    raw = metadata.get("preferences") if isinstance(metadata, dict) else None
    if not isinstance(raw, dict):
        return None
    try:
        return ActionPlanPreferences(**raw).model_dump()
    except ValueError:
        return None


def _item_meta(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Per-item extras by item id. Plans saved before ids were used store citations by position."""
    metadata = plan.get("generation_metadata") or {}
    if not isinstance(metadata, dict):
        return {}
    if isinstance(metadata.get("item_meta"), dict):
        return metadata["item_meta"]
    positional = metadata.get("item_sources")
    if isinstance(positional, list):
        return {
            str(item.get("action_item_id")): {"guideline_sources": sources or [], "factor_key": "general"}
            for item, sources in zip(plan.get("items") or [], positional)
        }
    return {}


def _decorate(plan: dict[str, Any], with_review: bool = True) -> dict[str, Any]:
    """Attach each item's citations, pillar, SHAP driver and goal, and the plan's review state."""
    metadata = plan.get("generation_metadata") or {}
    metadata = metadata if isinstance(metadata, dict) else {}
    drivers = metadata.get("drivers") or {}
    constraints = metadata.get("constraints")
    meta = _item_meta(plan)

    items = []
    for item in plan.get("items") or []:
        item_id = str(item.get("action_item_id"))
        extra = meta.get(item_id, {})
        factor_key = extra.get("factor_key", "general")
        pillar = extra.get("pillar") or default_pillar(factor_key)
        goal = action_plan_goals.saved_goal(extra)
        items.append(
            {
                **item,
                "source": item.get("source") or ("template" if extra.get("template_id") else "ai"),
                "locked": bool(item.get("locked", False)),
                "guideline_sources": extra.get("guideline_sources") or [],
                "factor_key": factor_key,
                "pillar": pillar,
                "driver": drivers.get(factor_key),
                "goal": goal,
                "template_id": extra.get("template_id"),
                "helps_with": extra.get("helps_with") or [],
            }
        )

    return {
        **plan,
        "items": items,
        "preferences": _saved_preferences(metadata),
        "quality": metadata.get("quality"),
        "constraints": constraints,
        "review": _review_state(plan, metadata, with_review),
        "reminders_by_default": _reminders_by_default(_saved_preferences(metadata)),
        "reassessment": _reassessment(plan, metadata),
        "generation": {key: metadata.get(key) for key in ("prompt_version", "ai_model", "temperature")},
    }


def _review_state(plan: dict[str, Any], metadata: dict[str, Any], with_review: bool) -> dict[str, Any]:
    """Where the plan is in the doctor's review, the latest review's note, and the doctor's standing note."""
    doctor_limits = (metadata.get("constraints") or {}).get("doctor") or {}
    directive = metadata.get("care_directive") or {}
    latest = storage.latest_plan_review(str(plan["action_plan_id"])) if with_review and plan.get("action_plan_id") else None
    reviewer = None
    if latest:
        from app.services import appointments

        reviewer = appointments.doctor_display_name(str(latest["doctor_id"]))
    return {
        "status": plan.get("review_status") or "not_reviewed",
        "modified_since_review": bool(plan.get("modified_since_review")),
        "requested_at": plan.get("review_requested_at"),
        "flags": list(plan.get("review_flags") or []),
        "reviewed_at": latest.get("reviewed_at") if latest else None,
        "reviewed_by": reviewer,
        "note_to_patient": latest.get("note_to_patient") if latest else None,
        # The doctor's standing note and whether an acute rule set their exercise clearance aside (this plan).
        "doctor_note": directive.get("doctor_note"),
        "clearance_suspended": bool(doctor_limits.get("clearance_suspended")),
    }


def _reassessment(plan: dict[str, Any], metadata: dict[str, Any]) -> dict[str, Any] | None:
    """When to run a new risk assessment, by the plan's risk tier (rules file `reassessment`)."""
    category = metadata.get("risk_category")
    months = rules()["reassessment"]["interval_months"].get(category) if category else None
    if not months:
        return None
    created = str(plan.get("created_at") or "")[:10]
    start = date.fromisoformat(created) if created else _today()
    return {"risk_category": category, "interval_months": months, "due_date": _add_months(start, int(months)).isoformat()}


def _add_months(start: date, months: int) -> date:
    month_index = start.month - 1 + months
    year, month = start.year + month_index // 12, month_index % 12 + 1
    for day in (start.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    return date(year, month, 28)


def _reminders_by_default(preferences: dict[str, Any] | None) -> bool:
    """True when one of the user's barriers turns reminders on by default (forgetful, in the rules file)."""
    barrier_rules = rules()["barriers"]
    return any(
        isinstance(barrier_rules.get(barrier), dict) and barrier_rules[barrier].get("reminders_on_by_default")
        for barrier in (preferences or {}).get("main_barriers") or []
    )


def _normalise_plan(
    plan: ActionPlanPayload,
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None,
    constraints: PlanConstraints | None = None,
    carried: list[dict[str, Any]] | None = None,
) -> ActionPlanPayload:
    """`carried`: the doctor's locked items from the previous plan; always kept, as written."""
    items = []
    for item in plan.items[:6]:
        payload = item.model_dump()
        payload["specific_examples"] = [example for example in payload["specific_examples"] if example.strip()][:4]
        payload["status"] = payload.get("status") or "not_started"
        payload["locked"] = False  # only the doctor locks items
        items.append(payload)

    factors = without_excluded(ordered_factors(assessment, assessment_input), constraints)
    excluded = set(constraints.doctor.topics_exclude) if constraints is not None and constraints.doctor else set()
    items = [item for item in items if item.get("factor_key") not in excluded]
    # Flagged factors first, then everyday topics (they only fill room that is left).
    keys = [factor.key for factor in factors] + [topic.key for topic in lifestyle_topics(assessment_input, preferences, constraints)]
    required = list(constraints.habits.required_factor_keys) if constraints else []
    included = list(constraints.doctor.topics_include) if constraints is not None and constraints.doctor else []
    if "medicine_adherence" in required:
        # Right after the follow-up items: a fixed, high-priority habit.
        follow_ups = sum(1 for key in keys[:2] if key in ("high_risk", "bp_urgent"))
        keys.insert(follow_ups, "medicine_adherence")
    exercise_off = constraints is not None and not constraints.exercise.allowed
    if "bp_urgent" in required:
        keys.insert(0, "bp_urgent")  # see a doctor soon comes first
    if "activity_safety" in required:
        # Right after the high-risk follow-up (or first, if there is none).
        keys.insert(1 if keys[:1] == ["high_risk"] else 0, "activity_safety")
    rank = {key: index for index, key in enumerate(keys)}

    # Required habits the AI did not cover get their vetted template.
    present = {(item.get("factor_key"), resolve_pillar(item.get("factor_key") or "general", item.get("pillar"))) for item in items}
    for key in required:
        if (key, "habits") not in present:
            items.append(
                action_plan_fallback_service.fallback_item_for(key, "habits", assessment, assessment_input, preferences, constraints)
            )
    # Topics the doctor asked for (only ones that apply): a vetted template when the AI left one out.
    open_pillars = [pillar for pillar in ("exercise", "diet", "habits") if not (exercise_off and pillar == "exercise")]
    for key in included:
        pillar = next((pillar for pillar in allowed_pillars(key) if pillar in open_pillars), None)
        if pillar and not any(item.get("factor_key") == key for item in items):
            items.append(
                action_plan_fallback_service.fallback_item_for(key, pillar, assessment, assessment_input, preferences, constraints)
            )
    # The doctor's diet limits and the salt-substitute rule also apply to vetted templates.
    items = [guarded for item in items if (guarded := action_plan_quality.clinical_guard(item, constraints)) is not None]
    # The doctor's own items go first (they win a duplicate title) and skip the checks above: the doctor wrote them.
    items = [dict(item) for item in carried or []] + items

    def top_up(pillar: Pillar) -> dict[str, Any] | None:
        """Fill an empty pillar: the most important flagged factor with a template for it, else prevention."""
        for factor in factors:
            if pillar in allowed_pillars(factor.key):
                template = action_plan_fallback_service.fallback_item_for(
                    factor.key, pillar, assessment, assessment_input, preferences, constraints
                )
                if template.get("factor_key") == factor.key:
                    guarded = action_plan_quality.clinical_guard(template, constraints)
                    if guarded is not None:
                        return guarded
        prevention = action_plan_fallback_service.fallback_item_for("general", pillar, assessment, assessment_input, preferences, constraints)
        guarded = action_plan_quality.clinical_guard(prevention, constraints)
        if guarded is None:
            # The doctor's food limits block every template for this pillar: a neutral item that names no food.
            guarded = action_plan_quality.clinical_guard(
                action_plan_fallback_service.last_resort_item(pillar, preferences, constraints), constraints
            )
        return guarded

    # Every pillar covered; start small = one per pillar; otherwise up to 6; ordered by priority.
    composed = compose_plan(
        items,
        rank,
        start_small=(preferences or {}).get("readiness") == "start_small",
        top_up=top_up,
        max_items=constraints.max_items if constraints else 6,
        required_keys={*required, *included},
        closed_pillars={"exercise"} if exercise_off else set(),
    )
    if "activity_safety" in required:
        _ensure_activity_question([item for item in composed if not item.get("locked")])
    action_plan_fallback_service.cover_barriers(composed, constraints)

    return ActionPlanPayload(
        title=plan.title,
        summary=plan.summary,
        items=composed,
        disclaimer=plan.disclaimer,
    )
