import re
import sys
from contextlib import nullcontext
from dataclasses import asdict
from datetime import date
from typing import Any

from app.models import ActionPlanItemPayload, ActionPlanPayload, ActionPlanPreferences
from app.services import (
    action_plan_ai_service,
    action_plan_allocation,
    action_plan_directives,
    action_plan_duplicates,
    action_plan_evidence,
    action_plan_fallback_service,
    action_plan_goals,
    action_plan_grounding as grounding,
    action_plan_planner,
    action_plan_quality,
    action_plan_reuse,
    action_plan_steps,
    action_plan_usefulness,
    score_card,
    storage,
)
from app.services.action_plan_constraints import PlanConstraints, build_constraints, rules, with_check_in_history
from app.services.action_plan_allocation import PlanUnbuildable
from app.services.action_plan_factors import (
    DOCTOR_FOLLOW_UP_KEY,
    ordered_factors,
    same_encounter_bp,
    shap_drivers,
    without_excluded,
)
from app.services.action_plan_lifestyle import lifestyle_topics
from app.services.action_plan_pillars import allowed_pillars, default_pillar, resolve_pillar
from app.services.lab_units import in_mmol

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
    for _ in range(3):
        metadata = (plan or {}).get("generation_metadata")
        if not (isinstance(metadata, dict) and metadata.get("v2_complete") is False):
            break
        # A V2 plan whose save never finished (§4.6): remove it and fall back to the previous complete plan.
        storage._delete_action_plan(plan["action_plan_id"])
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
    preferences = with_check_in_history(preferences, assessment_input)
    directive, directive_row = action_plan_directives.load_directive(user_id)
    assessment_input = _with_doctor_follow_up(assessment_input, directive)
    constraints = _constraints_for(assessment, assessment_input, preferences, directive)
    # The doctor's locked items carry over from the previous plan for this assessment.
    previous = storage.get_action_plan_for_assessment(assessment_id, user_id)
    carried = [_carry_over(item) for item in _decorate(previous, with_review=False)["items"] if item.get("locked")] if previous else []
    generated_by = "ai_assisted"
    ai_model: str | None = action_plan_ai_service.action_plan_model()
    generator = action_plan_ai_service.plan_generator()
    metadata: dict[str, Any] = {
        # rules: ready-made cards, no AI; legacy: the AI writes the whole plan; slots: the planner decides every item, the AI writes the text.
        "generator": generator,
        "fallback_used": False,
        "assessment_confidence": assessment.get("confidence_level"),
        # Used for the reassessment reminder (interval by risk tier in the rules file).
        "risk_category": assessment.get("risk_category"),
        # Reproducibility: which prompt and settings produced the AI items (overwritten below if the AI fails).
        **action_plan_ai_service.generation_settings(generator),
        "preferences": preferences,
        # Factors the model's SHAP explanation says raise the estimate, used to order and label items.
        "drivers": {key: asdict(driver) for key, driver in shap_drivers(assessment).items()},
        # Limits decided by rules before the AI ran (see config/action_plan_rules.yaml).
        "constraints": constraints.model_dump(),
        # The doctor's standing instructions exactly as they were when this plan was made (audit).
        "care_directive": action_plan_directives.snapshot(directive_row),
    }

    if grounding.v2_enabled():
        # What decides this plan; an explicit regeneration with the same key keeps the saved goals (Commit 5).
        metadata["plan_key"] = action_plan_reuse.plan_key(
            assessment, preferences, constraints, metadata["care_directive"], score_card.card_version_of(assessment) or _model_version(assessment)
        )
        metadata["plan_key_version"] = action_plan_reuse.KEY_VERSION
        metadata["based_on"] = {"plan": previous.get("action_plan_id") if previous else None,
                                "directive_updated_at": (directive_row or {}).get("updated_at")}

    if grounding.v2_enabled() and same_encounter_bp(assessment_input):
        return await _save_urgent_review(user_id, assessment, assessment_input, preferences, constraints, metadata)

    if grounding.v2_enabled() and regenerate:
        reused = _reuse_saved_goals(previous, metadata, assessment, assessment_input, preferences, constraints)
        if reused is not None:
            return await _save_plan(user_id, assessment, assessment_input, preferences, constraints, *reused)

    # V2: replacing an existing plan sends at most one writer request (no retries, rewrites or embeddings).
    capped = grounding.v2_enabled() and regenerate and previous is not None
    with (action_plan_ai_service.track_usage() as ai_usage,
          action_plan_ai_service.single_request() if capped else nullcontext() as cap):
        try:
            if generator == "rules":
                generated_by, ai_model = "rule_based", None
                plan = action_plan_fallback_service.generate_fallback_plan(assessment, assessment_input, preferences, constraints, carried)
                quality = {"checked": True, "method": "vetted_templates", "auto_fixed": 0, "replaced": []}
            elif generator == "slots":
                plan, quality, slots = _generate_slots(assessment, assessment_input, preferences, constraints, carried)
                # Structure only (factor, pillar, barriers, merged drivers): no text.
                metadata["slots"] = [item.summary() for item in slots]
                if not any(item.source == "ai" for item in plan.items):
                    generated_by = "rule_based"  # nothing the AI may write, or none of its text survived
            else:
                plan, numbers_allowed = action_plan_ai_service.generate_ai_action_plan(
                    assessment, assessment_input, preferences, constraints
                )
                if grounding.v2_enabled() and grounding.header_errors(plan.model_dump(), assessment_input, assessment.get("risk_score")):
                    raise RuntimeError("Unsupported number in plan heading, summary or disclaimer")
                items, quality = _quality_review(
                    [item.model_dump() for item in plan.items], numbers_allowed, assessment, assessment_input, preferences, constraints
                )
                plan = plan.model_copy(update={"items": [ActionPlanItemPayload(**item) for item in items]})
        except (action_plan_ai_service.AICacheMiss, PlanUnbuildable):
            # Replay-only evaluation: stop instead of quietly using templates. Unbuildable: templates hit the same limits.
            raise
        except Exception as error:
            print(f"[action-plan] ai_unavailable reason={type(error).__name__}: {error}", file=sys.stderr, flush=True)
            generated_by = "rule_based"
            ai_model = None
            metadata = {**metadata, "fallback_used": True, "fallback_reason": str(error), "ai_model": None}
            plan = action_plan_fallback_service.generate_fallback_plan(assessment, assessment_input, preferences, constraints, carried)
            # Templates are written and cited by hand, so they are vetted rather than machine-checked.
            quality = {"checked": True, "method": "vetted_templates", "auto_fixed": 0, "replaced": []}
    metadata["quality"] = quality
    # Token counts only (no text): what this plan cost, for the evaluation and cost tracking.
    metadata["ai_usage"] = ai_usage.as_dict()
    if cap is not None:
        metadata["regeneration"] = {"mode": "rebuild", "requests": cap.sent}

    normalised_plan = _normalise_plan(plan, assessment, assessment_input, preferences, constraints, carried).model_dump()
    if grounding.v2_enabled():
        metadata["action_plan_v2"] = True
        # Finalisation can insert mandatory actions and change barrier text. Check the actual payload too.
        normalised_plan, metadata["quality"]["final_check_replaced"] = _ground_final_plan(
            normalised_plan, assessment, assessment_input, preferences, constraints, carried
        )
        # Which duty each action carries (rule ids read from the saved examples) and the drivers left uncovered.
        metadata["allocation"] = action_plan_allocation.allocation_audit(
            normalised_plan["items"], _plan_drivers(assessment, assessment_input, constraints)
        )
        # The evidence claim behind each card's citations (config/action_plan_evidence.yaml), by position.
        metadata["evidence"] = {
            "version": action_plan_evidence.evidence()["version"],
            "items": [action_plan_evidence.claim_ids(item.get("guideline_sources")) for item in normalised_plan["items"]],
        }
    return await _save_plan(user_id, assessment, assessment_input, preferences, constraints, normalised_plan, generated_by, ai_model, metadata)


async def _save_plan(
    user_id: str,
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None,
    constraints: PlanConstraints,
    normalised_plan: dict[str, Any],
    generated_by: str,
    ai_model: str | None,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    # Score only: how specific and personal the final plan is (never changes it). Codes and counts, no text.
    metadata["quality"]["usefulness"] = action_plan_usefulness.score_plan(
        normalised_plan["items"], assessment, assessment_input, preferences, constraints.model_dump()
    )
    extras = [_pop_extras(item, _session_cap(item, preferences, constraints)) for item in normalised_plan["items"]]
    v2 = grounding.v2_enabled()
    if v2:
        _check_not_stale(assessment.get("assessment_id"), user_id, metadata)
        metadata["v2_complete"] = False  # until the items' metadata is written and the reload matches (§4.6)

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
    if not v2:
        storage.update_action_plan_metadata(saved["action_plan_id"], metadata)
    else:
        try:
            # An explicit order (reads never depend on timestamps), then verify the stored plan before it counts.
            metadata["item_order"] = [item["action_item_id"] for item in saved["items"]]
            storage.update_action_plan_metadata(saved["action_plan_id"], metadata)
            intended = [action_plan_reuse.goal_signature({**item, **extra, "locked": bool(item.get("locked"))})
                        for item, extra in zip(saved["items"], extras)]
            reloaded = storage.get_action_plan(saved["action_plan_id"], user_id)
            if not reloaded or [action_plan_reuse.goal_signature(item) for item in _decorate(reloaded, with_review=False)["items"]] != intended:
                raise PlanUnbuildable("the stored plan does not match the plan that was built")
            metadata["v2_complete"] = True
            storage.update_action_plan_metadata(saved["action_plan_id"], metadata)
        except Exception:
            storage._delete_action_plan(saved["action_plan_id"])  # never leave a half-saved plan as the latest
            raise
    review_flags = constraints.doctor.review_flags if constraints.doctor else []
    if review_flags:
        # An acute safety rule overrode the doctor's instructions: back into the doctor's review queue.
        storage.request_plan_review(saved["action_plan_id"], review_flags)
        saved = {**saved, "review_requested_at": saved.get("review_requested_at") or storage._now(), "review_flags": review_flags}
    return _decorate({**saved, "generation_metadata": metadata})


def _reuse_saved_goals(
    previous: dict[str, Any] | None,
    metadata: dict[str, Any],
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None,
    constraints: PlanConstraints,
) -> tuple[dict[str, Any], str, str | None, dict[str, Any]] | None:
    """V2 New plan with unchanged inputs: the latest plan's actions in saved order, with new first steps where one AI
    request gives a safe one (design §4.5).
    Returns (plan payload, generated_by, ai_model, metadata), or None to plan normally (reason in metadata)."""
    items, reason = action_plan_reuse.reusable_items(
        previous, metadata["plan_key"], lambda item: _session_cap(item, preferences, constraints),
        {tactic.barrier for tactic in constraints.barriers},
    )
    # Ready-made cards never carry over AI wording from a plan made with another setting, nor the other way round.
    used, now = ((previous or {}).get("generation_metadata") or {}).get("generator"), metadata["generator"]
    if items is not None and used != now and "rules" in (used, now):
        items, reason = None, "generator_changed"
    if items is not None:
        reason = _reuse_safety_problem(items, assessment, assessment_input, preferences, constraints) or reason
    metadata["reuse"] = {"reused": reason == "reused", "reason": reason, "from_plan": (previous or {}).get("action_plan_id")}
    if reason != "reused":
        return None
    previous_meta = previous["generation_metadata"]
    for key in ("generator", "prompt_version", "ai_model", "temperature", "reasoning_effort", "slots"):
        if key in previous_meta:
            metadata[key] = previous_meta[key]
    with action_plan_ai_service.track_usage() as ai_usage:
        items, metadata["regeneration"] = (items, {"mode": "same_plan", "requests": 0, "accepted": 0}) if now == "rules" else action_plan_steps.vary_first_steps(
            items, preferences, constraints,
            allowed_for=lambda item: grounding.allowlist(
                assessment_input, assessment.get("risk_score"),
                action_plan_fallback_service.fallback_item_for(
                    item["factor_key"], item["pillar"], assessment, assessment_input, preferences, constraints
                ), item,
            ),
            # Figures: the step may use no clinical figure the saved card doesn't already show.
            review=lambda item, peers: _review_candidate(
                item, action_plan_quality.allowed_numbers(item["reason"], item["target"]), constraints, None, peers
            ),
            plan_problem=lambda changed: _reuse_safety_problem(changed, assessment, assessment_input, preferences, constraints),
        )
    metadata.update(
        fallback_used=False,
        quality={"checked": True, "method": "reused_goals", "auto_fixed": 0, "replaced": []},
        ai_usage=ai_usage.as_dict(),
        action_plan_v2=True,
        allocation=action_plan_allocation.allocation_audit(items, _plan_drivers(assessment, assessment_input, constraints)),
        evidence={"version": action_plan_evidence.evidence()["version"],
                  "items": [action_plan_evidence.claim_ids(item.get("guideline_sources")) for item in items]},
    )
    plan = {key: previous[key] for key in ("title", "summary")}
    plan.update(items=items, disclaimer=action_plan_fallback_service.DISCLAIMER)
    generated_by, ai_model = previous.get("generated_by") or "rule_based", previous.get("ai_model")
    if generated_by == "rule_based" and metadata["regeneration"]["accepted"]:
        # The template plan now shows AI-written steps, so it may no longer be labelled as rules only.
        generated_by, ai_model = "ai_assisted", metadata["regeneration"]["ai_model"]
        metadata["ai_model"] = ai_model
    return plan, generated_by, ai_model, metadata


def _reuse_safety_problem(
    items: list[dict[str, Any]], assessment: dict[str, Any], assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None, constraints: PlanConstraints,
) -> str | None:
    """Why saved actions can't be reused under the current limits, or None: a limit or number check fails, or a
    required duty is no longer on any card."""
    for item in items:
        if not item["locked"] and action_plan_quality.review_against_constraints(item, constraints, rules()):
            return "unsafe_under_current_limits"
    plan = {"title": "", "summary": "", "disclaimer": "", "items": items}
    if grounding.grounding_errors(plan, assessment, assessment_input, preferences, constraints):
        return "unverified_numbers"
    embedded = {entry["duty"] for entry in action_plan_allocation.allocation_audit(items, [])["embedded"]}
    present = {item["factor_key"] for item in items} | embedded
    if any(key not in present for key in constraints.habits.required_factor_keys):
        return "missing_required_duty"
    return None


async def _save_urgent_review(
    user_id: str,
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None,
    constraints: PlanConstraints,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """V2, systolic >= 210 or diastolic >= 120: save the one fixed urgent card (no writer, no carried items).
    Earlier plans stay as they are; reminders and the reassessment date are off for this plan."""
    plan = action_plan_fallback_service.urgent_review_plan(assessment_input)
    if grounding.grounding_errors(plan, assessment, assessment_input, preferences, constraints):
        raise PlanUnbuildable("the urgent review card failed the number check")  # a template bug: never save it
    with action_plan_ai_service.track_usage() as ai_usage:
        pass  # no AI call: the counts stay zero
    metadata = {
        **metadata,
        "ai_model": None,
        "action_plan_v2": True,
        "urgent_bp_review": True,
        "quality": {"checked": True, "method": "vetted_templates", "auto_fixed": 0, "replaced": []},
        "ai_usage": ai_usage.as_dict(),
        "allocation": {"embedded": [], "missed_drivers": []},
    }
    return await _save_plan(user_id, assessment, assessment_input, preferences, constraints, plan, "rule_based", None, metadata)


def _check_not_stale(assessment_id: str | None, user_id: str, metadata: dict[str, Any]) -> None:
    """V2: a newer plan or doctor instruction saved while this one was built makes it stale: discard it (§4.6)."""
    based_on = metadata.get("based_on") or {}
    latest = storage.get_action_plan_for_assessment(assessment_id, user_id) if assessment_id else None
    _, row = action_plan_directives.load_directive(user_id)
    if (latest or {}).get("action_plan_id") != based_on.get("plan") or (row or {}).get("updated_at") != based_on.get("directive_updated_at"):
        raise PlanUnbuildable("a newer plan or doctor instruction was saved while this plan was being built")


def _plan_drivers(assessment: dict[str, Any], assessment_input: dict[str, Any], constraints: PlanConstraints) -> list[str]:
    """The risk drivers a plan should cover: SHAP drivers that are flagged and not left out by the doctor."""
    flagged = {factor.key for factor in without_excluded(ordered_factors(assessment, assessment_input), constraints)}
    return [key for key in shap_drivers(assessment) if key in flagged]


def _ground_final_plan(
    plan: dict[str, Any],
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None,
    constraints: PlanConstraints,
    carried: list[dict[str, Any]],
) -> tuple[dict[str, Any], int]:
    """Final number check (flag on). Items that fail get their vetted template, then the plan is finalised again
    (idempotent) so barriers and required habits stay covered. Returns the plan and how many items were replaced.
    A second failure, or a failing heading, means a template or code bug, so it stops instead of saving."""
    failing = set(grounding.failing_items(plan, assessment, assessment_input, preferences, constraints))
    if failing:
        items = [
            action_plan_fallback_service.fallback_item_for(
                item["factor_key"], item["pillar"], assessment, assessment_input, preferences, constraints
            ) if index in failing else item
            for index, item in enumerate(plan["items"])
        ]
        payload = ActionPlanPayload(**{**plan, "items": [ActionPlanItemPayload(**item) for item in items]})
        plan = _normalise_plan(payload, assessment, assessment_input, preferences, constraints, carried).model_dump()
    if grounding.grounding_errors(plan, assessment, assessment_input, preferences, constraints):
        raise PlanUnbuildable("Unable to verify the numbers in the final action plan")
    return plan, len(failing)


def _generate_slots(
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None,
    constraints: PlanConstraints,
    carried: list[dict[str, Any]],
) -> tuple[ActionPlanPayload, dict[str, Any], list[action_plan_planner.PlannedItem]]:
    """Slots generator: plan every item, have the AI write the text of the items it may write, check that text.

    Rewrites and replacements keep the item's planned goal, barriers and merged drivers. Items the AI may not
    write (the doctor's, the medicine habit, urgent BP, activity safety) keep their vetted text.
    """
    action_plan_ai_service._require_ai()  # no key: stop before retrieval, so the caller falls back at once
    planned = action_plan_planner.plan_items(assessment, assessment_input, preferences, constraints, carried)
    context = {"assessment": assessment, "assessment_input": assessment_input, "preferences": preferences, "constraints": constraints}
    texts = action_plan_ai_service.generate_ai_item_texts(planned, context)
    by_slot = {item.slot_id: item for item in planned}
    merged = [action_plan_planner.merge_text(item, texts.get(item.slot_id)) for item in planned]
    slot_key = action_plan_planner.SLOT_KEY

    def rewrite(item: dict[str, Any], others: list[str], feedback: list[str]) -> tuple[dict[str, Any], set[str]] | None:
        slot = by_slot[item[slot_key]]
        text = action_plan_ai_service.generate_ai_slot_rewrite(slot, context, item, others, feedback)
        return (action_plan_planner.merge_text(slot, text), slot.numbers_allowed) if text else None

    reviewed, quality = _quality_review(
        [item for item in merged if item["source"] == "ai"],
        set(),
        assessment,
        assessment_input,
        preferences,
        constraints,
        numbers_for=lambda item: by_slot[item[slot_key]].numbers_allowed,
        rewrite=rewrite,
        template_for=lambda item: action_plan_planner.merge_text(by_slot[item[slot_key]], None),
        fixed_peers=[item for item in merged if item["source"] != "ai"],
    )
    if grounding.v2_enabled():
        # A slot with no usable answer silently keeps its template before the review, so it must be counted here.
        quality["proposals"] = {"requested": sum(item.ai_writable for item in planned), "received": len(texts)}
    reviewed_by_slot = {item[slot_key]: item for item in reviewed}
    items = [
        reviewed_by_slot.get(item[slot_key]) if item["source"] == "ai" else item
        for item in merged
    ]
    items = [item for item in items if item is not None]  # an exercise item removed when exercise is off
    payload = ActionPlanPayload(
        title=action_plan_fallback_service.plan_title(assessment.get("risk_category")),
        summary=action_plan_fallback_service._summary(items),
        items=[ActionPlanItemPayload(**item) for item in items],
        disclaimer=action_plan_fallback_service.DISCLAIMER,
    )
    return payload, quality, planned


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

    allowed = None
    if grounding.v2_enabled():
        goal = action_plan_goals.saved_goal(meta)
        if not goal or goal["sessions_per_week"] > _session_cap(current, preferences, constraints):
            raise ActionPlanConflict("This goal needs a new plan before it can be swapped.")
        reference = action_plan_fallback_service.fallback_item_for(
            factor_key, current["pillar"], assessment, assessment_input, preferences, constraints
        )
        allowed = grounding.allowlist(assessment_input, assessment.get("risk_score"), reference, goal)

    decorated_items = _decorate(plan, with_review=False)["items"]
    original = next(entry for entry in decorated_items if entry["action_item_id"] == action_item_id)
    peers = [entry for entry in decorated_items if entry["action_item_id"] != action_item_id]
    alternative: dict[str, Any] | None = None
    feedback: list[str] | None = None
    try:
        if metadata.get("generator") in {"slots", "rules"}:
            alternative = _swap_slot(plan, item, meta, assessment, assessment_input, preferences, constraints, other_titles, allowed,
                                     peers, original)
        else:
            for _ in range(2):  # one retry, told what was wrong with the first attempt
                candidate, numbers_allowed = action_plan_ai_service.generate_ai_alternative_item(
                    assessment, assessment_input, current, other_titles, preferences, feedback, constraints
                )
                cleaned, _ = action_plan_quality.strip_refs({**candidate.model_dump(), "pillar": current["pillar"]})
                issues = _review_candidate(cleaned, numbers_allowed, constraints, allowed, peers, original)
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
    if allowed:
        alternative.update(goal)
        # Checklist phrases and merged drivers stay with the action's slot (action_plan_allocation).
        action_plan_allocation.carry_embedded(item, alternative, list(meta.get("also_covers") or []))
        if grounding.item_errors(alternative, allowed) or action_plan_quality.review_against_constraints(alternative, constraints, rules()):
            raise RuntimeError("We couldn't verify the alternative for this goal. Please try again.")
    alternative["status"] = "not_started"
    alternative.pop(action_plan_planner.SLOT_KEY, None)
    extras = _pop_extras(alternative, _session_cap({**alternative, "pillar": current["pillar"]}, preferences, constraints))
    storage.update_action_item(action_plan_id, action_item_id, alternative)

    item_meta[action_item_id] = {**extras, "factor_key": current["factor_key"], "pillar": current["pillar"]}
    metadata["item_meta"] = item_meta
    storage.update_action_plan_metadata(action_plan_id, metadata)
    _mark_modified_since_review(plan)
    return _decorate(storage.get_action_plan(action_plan_id, user_id) or plan)


def _swap_slot(
    plan: dict[str, Any],
    item: dict[str, Any],
    meta: dict[str, Any],
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None,
    constraints: PlanConstraints,
    other_titles: list[str],
    allowed: grounding.Allowlist | None,
    peers: list[dict[str, Any]] | None = None,
    original: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """A slots plan's swap: new text for the same planned item. Goal, barriers, merged drivers and pillar stay;
    excerpts and numbers are fetched again for the item. One retry with the problems found."""
    action_plan_ai_service._require_ai()
    decorated = next(entry for entry in _decorate(plan, with_review=False)["items"] if entry["action_item_id"] == item["action_item_id"])
    planned = action_plan_planner.planned_from_item(decorated, assessment, assessment_input, preferences, constraints)
    context = {"assessment": assessment, "assessment_input": assessment_input, "preferences": preferences, "constraints": constraints}
    feedback: list[str] | None = None
    for _ in range(2):
        text = action_plan_ai_service.generate_ai_slot_rewrite(planned, context, decorated, other_titles, feedback)
        if text is None:
            feedback = ["the previous answer did not match the schema"]
            continue
        cleaned, _ = action_plan_quality.strip_refs(action_plan_planner.merge_text(planned, text))
        issues = _review_candidate(cleaned, planned.numbers_allowed, constraints, allowed, peers, original)
        if not issues:
            return cleaned
        feedback = action_plan_quality.describe(issues)
    return None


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


def request_review(action_plan_id: str, user_id: str, doctor_id: str | None = None) -> dict[str, Any]:
    """"Ask my doctor to review": queue this plan for the patient's doctor. A patient without one chooses `doctor_id`.

    Idempotent: a plan already waiting keeps its first request time; a reviewed plan is queued again only if the
    patient changed it since the review.
    """
    from app.services import appointments

    plan = storage.get_action_plan(action_plan_id, user_id)
    if not plan:
        raise ActionPlanNotFound("Action plan not found")
    try:
        appointments.assign_doctor(user_id, doctor_id)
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


def _review_candidate(
    item: dict[str, Any], numbers_allowed: set[str], constraints: PlanConstraints | None,
    allowed: grounding.Allowlist | None,
    peers: list[dict[str, Any]] | None = None,
    original: dict[str, Any] | None = None,
) -> list[action_plan_quality.Issue]:
    """Checks for one machine-written item, used by every writer, rewrite and swap. With the V2 flag also: word
    limits, merged drivers the text never addresses, refs from another slot, the same action as another card
    (`peers`) and, for a swap or rewrite, the same action as the one it replaces (`original`)."""
    issues = action_plan_quality.review_item(item, numbers_allowed, constraints)
    if allowed and grounding.item_errors(item, allowed):
        issues.append(action_plan_quality.Issue(
            "ungrounded_number", "Use only the supplied patient metrics and the exact goal amounts and frequency."
        ))
    if grounding.v2_enabled():
        issues += _v2_issues(item, peers or [], original)
    return issues


def _v2_issues(item: dict[str, Any], peers: list[dict[str, Any]], original: dict[str, Any] | None) -> list[action_plan_quality.Issue]:
    Issue = action_plan_quality.Issue
    issues = []
    result, detail = action_plan_usefulness.check_too_long(item)
    if result == "fail":
        issues.append(Issue("too_long", f"{detail}; keep every field within its word limit"))
    missing = action_plan_allocation.unsupported_merges(item)
    if missing:
        issues.append(Issue("unsupported_merge", f"also covers {', '.join(missing)} but the text never addresses it"))
    if item.get("_foreign_refs"):
        issues.append(Issue("foreign_reference", "cite only the excerpts given for this slot"))
    if action_plan_duplicates.duplicates_of(item, peers):
        issues.append(Issue("duplicate_action", "the same action as another card in other words; write a different action"))
    if original is not None and action_plan_duplicates.same_action(item, original, with_goal=False):
        issues.append(Issue("same_as_original", "the same action as the one it replaces; take a clearly different approach"))
    return issues


def _quality_review(
    items: list[dict[str, Any]],
    numbers_allowed: set[str],
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None,
    constraints: PlanConstraints | None = None,
    numbers_for: Any = None,
    rewrite: Any = None,
    template_for: Any = None,
    fixed_peers: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Check each AI item against the safety rules and the plan's constraints.

    Leaked refs and an invalid pillar are fixed automatically; anything else gets one AI rewrite with the
    problems as feedback, then a vetted template for the same factor and pillar.

    The slots generator passes `numbers_for(item)` (the item's own allowed numbers), `rewrite(item, others,
    feedback) -> (item, numbers) | None` and `template_for(item)`, so a rewrite or replacement keeps the item's
    planned goal, barriers and merged drivers. `fixed_peers`: the plan's items that are not reviewed here (vetted
    templates, the doctor's): with the V2 flag an AI item may not repeat them or an item already accepted.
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
        item_numbers = numbers_for(cleaned) if numbers_for else numbers_allowed
        reference = None
        allowed = None
        if grounding.v2_enabled():
            reference = template_for(cleaned) if template_for else action_plan_fallback_service.fallback_item_for(
                factor_key, pillar, assessment, assessment_input, preferences, constraints
            )
            allowed = grounding.allowlist(assessment_input, assessment.get("risk_score"), reference, reference)
        peers = [*(fixed_peers or []), *reviewed]
        issues = _review_candidate(cleaned, item_numbers, constraints, allowed, peers)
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
            if action_plan_ai_service.request_capped():
                pass  # a rebuild has no repair request: straight to the vetted template
            elif rewrite is not None:
                rewritten = rewrite(cleaned, others, action_plan_quality.describe(issues))
                if rewritten is not None:
                    candidate_clean, _ = action_plan_quality.strip_refs(rewritten[0])
                    if not _review_candidate(candidate_clean, rewritten[1], constraints, allowed, peers):
                        replacement = candidate_clean
            else:
                candidate, candidate_numbers = action_plan_ai_service.generate_ai_alternative_item(
                    assessment, assessment_input, cleaned, others, preferences, action_plan_quality.describe(issues), constraints
                )
                candidate_clean, _ = action_plan_quality.strip_refs({**candidate.model_dump(), "pillar": pillar})
                if not _review_candidate(candidate_clean, candidate_numbers, constraints, allowed, peers):
                    replacement = candidate_clean
        except action_plan_ai_service.AICacheMiss:
            raise
        except Exception as error:
            print(f"[action-plan] quality_rewrite_failed {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        how = "rewritten"
        if replacement is None:
            how = "template"
            replacement = reference or (template_for(cleaned) if template_for else action_plan_fallback_service.fallback_item_for(
                factor_key, pillar, assessment, assessment_input, preferences, constraints
            ))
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
        "also_covers": list(item.pop("also_covers", None) or []),
        **({"step_source": step_source} if (step_source := item.pop("step_source", None)) else {}),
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


ACTIVITY_QUESTION = action_plan_fallback_service.ACTIVITY_QUESTION
_DOCTOR_WORDS = re.compile(r"\b(doctor|clinic|gp|healthcare provider|physician)\b", re.IGNORECASE)


def _is_activity_question(item: dict[str, Any], factor_key: str, constraints: PlanConstraints | None) -> bool:
    if constraints is None or "activity_safety" not in constraints.habits.required_factor_keys:
        return False
    if item.get("pillar") != "habits" or "habits" in allowed_pillars(factor_key):
        return False
    text = " ".join(str(item.get(field) or "") for field in ("title", "next_step", "reason"))
    return bool(_DOCTOR_WORDS.search(text))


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

    order = {str(item_id): index for index, item_id in enumerate(metadata.get("item_order") or [])}
    rows = sorted(plan.get("items") or [], key=lambda row: order.get(str(row.get("action_item_id")), len(order)))
    items = []
    for item in rows:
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
                "also_covers": extra.get("also_covers") or [],
            }
        )

    return {
        **plan,
        "items": in_mmol(items),  # plans written while the app used mg/dL
        "preferences": _saved_preferences(metadata),
        "quality": metadata.get("quality"),
        "constraints": constraints,
        "review": _review_state(plan, metadata, with_review),
        "reminders_by_default": _reminders_by_default(_saved_preferences(metadata)) and not metadata.get("urgent_bp_review"),
        "reassessment": None if metadata.get("urgent_bp_review") else _reassessment(plan, metadata),
        "generation": {key: metadata.get(key) for key in ("generator", "prompt_version", "ai_model", "temperature", "reasoning_effort")},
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


def _model_version(assessment: dict[str, Any]) -> str | None:
    explanation = assessment.get("explanation")
    model = explanation.get("risk_model") if isinstance(explanation, dict) else None
    return f"{model['model_name']} {model.get('model_version') or 'no percentage'}" if model else None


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
    """Safety net for any plan (AI or template): tidy each item, then finalise_items (required habits, doctor
    topics and food limits, pillars, item cap, barriers). `carried`: the doctor's locked items from the previous
    plan; always kept, as written. Running it on an already finalised plan changes nothing."""
    items = []
    # Locked items come only from `carried` (a plan's own locked copies are dropped, then carried re-adds them).
    for item in [item for item in plan.items if not item.locked][:6]:
        payload = item.model_dump()
        payload["specific_examples"] = [example for example in payload["specific_examples"] if example.strip()][:4]
        payload["status"] = payload.get("status") or "not_started"
        payload["locked"] = False  # only the doctor locks items
        items.append(payload)

    composed = action_plan_fallback_service.finalise_items(items, assessment, assessment_input, preferences, constraints, carried)
    return ActionPlanPayload(
        title=plan.title,
        summary=plan.summary,
        items=composed,
        disclaimer=plan.disclaimer,
    )
