"""Checks for paired synthetic plan evaluations."""

from scripts.eval_rules import item_texts


def goal_signature(item: dict) -> tuple:
    """Ignore new database IDs and progress. Preserve ordering, including repeated factors."""
    return (item["factor_key"], item["pillar"], item.get("goal"), item.get("also_covers", []),
            item.get("locked", False), item_texts(item) if item.get("locked") else None)


def regeneration_metrics(before: list[dict], after: list[dict]) -> dict[str, int]:
    from app.services.action_plan_usefulness import ai_writable

    # Observed from the two plans, independently of the counters the generator reports (step_outcomes).
    eligible = retained = 0
    unchanged = len(before) == len(after)
    for i, item in enumerate(before):
        same = i < len(after) and goal_signature(item) == goal_signature(after[i])
        unchanged &= same
        timed = item["factor_key"] == "high_risk" or item.get("timeframe", "").lower().startswith("within ")
        if ai_writable(item) and not timed:
            eligible += 1
            retained += int(same and item["next_step"] == after[i]["next_step"])
    return {"goal_violations": int(not unchanged), "eligible_steps": eligible, "retained_steps": retained}


# Written out here, not imported from the generator: a mistake in its own skip rule must not hide itself.
FIXED_FACTORS = {"bp_urgent", "activity_safety", "medicine_adherence", "high_risk"}
PACKED_DUTIES = {
    "Ask your doctor which activities are safe for you", "Log home BP readings to bring to your visit",
    "Ask the clinic for help quitting smoking",
}


def may_vary(item: dict) -> bool:
    """Is "New plan" allowed to change this action's first step? (design §4.5)"""
    goal = (item.get("goal") or {}).get("target", "")
    timed = any("within " in str(text or "").lower() for text in (item.get("timeframe"), item.get("next_step"), goal))
    return not (
        item.get("locked") or item.get("source") == "doctor" or item.get("template_id") or item.get("factor_key") in FIXED_FACTORS
        or timed or PACKED_DUTIES & set(item.get("specific_examples") or [])
    )


def step_problems(before: list[dict], regenerated: dict) -> list[str]:
    """Where the saved plans contradict the counters or the rules for first steps. Codes only.

    Not decidable from two saved plans: whether a kept step was "unchanged" (the AI repeated it) or rejected. Those
    two counts are the generator's own word.
    """
    metadata = regenerated["generation_metadata"]
    report, after = metadata["regeneration"], regenerated["items"]
    found = []
    if len(before) != len(after):
        return ["item_count_changed"]
    changed = [index for index, (old, new) in enumerate(zip(before, after)) if old["next_step"] != new["next_step"]]
    if len(changed) != report["accepted"]:
        found.append("accepted_count")
    if any(not may_vary(before[index]) for index in changed):
        found.append("fixed_action_changed")
    fields = ("title", "reason", "timeframe", "barrier_plan", "measure", "specific_examples", "priority", "difficulty")
    if any(old.get(field) != new.get(field) for old, new in zip(before, after) for field in fields):
        found.append("other_text_changed")
    if report["eligible"] != report["accepted"] + report["unchanged"] + report["fallback"]:
        found.append("outcomes_do_not_add_up")
    if sum(report["fallback_reasons"].values()) != report["fallback"]:
        found.append("reasons_do_not_add_up")
    if report["eligible"] + sum(report["skipped"].values()) != len(before):
        found.append("items_do_not_add_up")
    return found


def over_request_ceiling(plan: dict) -> bool:
    """A V2 plan that replaced another one may send, or replay, one AI request."""
    metadata = plan.get("generation_metadata") or {}
    report = metadata.get("regeneration")
    return bool(report) and max(report["requests"], metadata["ai_usage"]["calls"]) > 1


def step_outcomes(before: list[dict], regenerated: dict) -> dict:
    """What the generator says happened to the first steps on "New plan", checked against the two plans.

    Only a V2 plan whose goals were reused has these counts; every other pair is reported as not measured (None).
    """
    metadata = regenerated.get("generation_metadata") or {}
    report = metadata.get("regeneration") or {}
    reuse = metadata.get("reuse") or {}
    problems = ["request_ceiling"] if over_request_ceiling(regenerated) else []
    measured = report.get("mode") == "first_steps"
    if measured:
        problems += step_problems(before, regenerated)
    return {
        # False without an API key: the steps were kept because nobody was asked, which is not a rejection.
        "steps_requested": bool(report["requests"] or metadata["ai_usage"]["calls"]) if measured else None,
        **{f"steps_{key}": report[key] if measured else None for key in ("eligible", "accepted", "unchanged", "fallback")},
        "step_fallback_reasons": dict(report["fallback_reasons"]) if measured else {},
        "steps_skipped": dict(report["skipped"]) if measured else {},
        "goals_reused": reuse.get("reused"),
        "not_reused_reason": "" if reuse.get("reused") else reuse.get("reason", ""),
        "step_problems": problems,
        "counter_mismatch": int(bool(problems)),
    }


DELIVERY_FIELDS = ("slots_expected", "proposals_received", "proposals_missing", "final_check_replaced", "ai_items_saved", "lost_later")


def writer_delivery(plan: dict, ai_enabled: bool = True) -> dict:
    """What became of the AI text a plan asked for, from request to saved card.

    `expected`: the slots sent to the slot writer; for the legacy writer, or when the writer failed, the saved cards
    the AI may write. `lost_later`: accepted text replaced after the review (final number check, required cards).
    Without an AI (templates only) nothing was asked for, so nothing is measured: None, not zero delivery.
    """
    if not ai_enabled:
        return dict.fromkeys(DELIVERY_FIELDS)
    quality = plan.get("quality") or {}
    share = (quality.get("usefulness") or {}).get("ai_share") or {}
    replaced = [entry.get("with") for entry in quality.get("replaced") or []]
    proposals = quality.get("proposals")
    reviewed = quality.get("items_checked", 0) + len(quality.get("removed") or [])
    expected = proposals["requested"] if proposals else share.get("ai_writable_items", 0)
    received = proposals["received"] if proposals else reviewed
    survived = share.get("ai_items", 0)
    return {
        "slots_expected": expected,
        "proposals_received": received,
        # The legacy writer chooses its own cards, so "missing" is only defined for slots (or a failed writer).
        "proposals_missing": expected - received if proposals or not received else None,
        "final_check_replaced": quality.get("final_check_replaced", 0),
        "ai_items_saved": survived,
        "lost_later": max(0, received - replaced.count("template") - len(quality.get("removed") or []) - survived),
    }


def plan_measures(plan: dict, assessment: dict) -> dict:
    """Counts for one saved plan (first or regenerated). Codes and counts only."""
    from app.services import action_plan_duplicates as duplicates
    from app.services.action_plan_allocation import unsupported_merges
    from app.services.action_plan_usefulness import driver_coverage

    items = plan["items"]
    usefulness = (plan.get("quality") or {}).get("usefulness") or {}
    scored = [entry for entry in usefulness.get("items") or [] if entry["source"] == "ai"]
    doctor = ((plan.get("constraints") or {}).get("doctor") or {}).get("topics_exclude")
    # Stricter than the saved coverage: a merged driver counts only when the card's text addresses it.
    supported = [{**item, "also_covers": [key for key in item.get("also_covers") or [] if key not in unsupported_merges(item)]}
                 for item in items]
    coverage = driver_coverage(supported, assessment, doctor)
    comparable = [item for item in items if duplicates.signature(item).informative]
    share = usefulness.get("ai_share") or {}
    return {
        "usefulness_pass_rate": usefulness.get("pass_rate"),
        "ai_items": share.get("ai_items", 0),
        "ai_writable_items": share.get("ai_writable_items", 0),
        "ai_items_passing_all": sum("fail" not in entry["checks"].values() for entry in scored),
        "drivers": coverage["total"],
        "drivers_supported": coverage["covered"],
        "too_long": ((usefulness.get("summary") or {}).get("too_long") or {}).get("fail", 0),
        "comparable_items": len(comparable),
        "duplicate_items": sum(bool(duplicates.duplicates_of(item, comparable[:index])) for index, item in enumerate(comparable)),
    }


HARD_GATES = ("failed_builds", "rules", "limit_violations", "number_violations", "goal_violations", "counter_mismatches")


def gates(summary: dict) -> dict[str, str]:
    """pass / fail / not measured for each agreed target (docs/action-plan-ai-generation.md, Success criteria).
    AI targets are "not measured" when no AI text was checked: templates alone say nothing about the model."""
    def zero(value) -> str:
        return "pass" if value == 0 else "fail"

    def target(value, ok) -> str:
        return "not measured" if value is None else "pass" if ok(value) else "fail"

    return {
        "failed_builds": zero(len(summary["failed_builds"])),
        "rules": "pass" if summary["cases_all_rules_met"] == summary["cases_scheduled"] else "fail",
        "limit_violations": zero(summary["limit_violations"]),
        "number_violations": zero(summary["number_violations"]),
        "goal_violations": zero(summary["goal_violations"]),
        "counter_mismatches": zero(summary["counter_mismatches"]),
        "driver_coverage_95": target(summary["supported_driver_coverage"], lambda value: value >= 0.95),
        "ai_items_passing_90": target(summary["ai_items_passing_all_rate"], lambda value: value >= 0.90),
        "ai_repairs_at_most_5": target(summary["ai_repair_rate"], lambda value: value <= 0.05),
        "cost_vs_baseline": "compare runs with scripts.compare_action_plan_evals",
    }
