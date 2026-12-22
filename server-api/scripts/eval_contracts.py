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


def step_outcomes(before: list[dict], regenerated: dict) -> dict:
    """What the generator says happened to the first steps on "New plan", checked against the two plans.

    Only a V2 plan whose goals were reused has these counts; every other pair is reported as not measured (None).
    `counter_mismatch`: the plans show a different number of new steps than the generator reported.
    """
    metadata = regenerated.get("generation_metadata") or {}
    report = metadata.get("regeneration") or {}
    reuse = metadata.get("reuse") or {}
    empty = {"steps_requested": None, "steps_eligible": None, "steps_accepted": None, "steps_unchanged": None, "steps_fallback": None,
             "step_fallback_reasons": {}, "steps_skipped": {}, "counter_mismatch": 0,
             "goals_reused": reuse.get("reused"), "not_reused_reason": "" if reuse.get("reused") else reuse.get("reason", "")}
    if report.get("mode") != "first_steps":
        return empty
    after = regenerated["items"]
    changed = sum(old["next_step"] != new["next_step"] for old, new in zip(before, after))
    return {
        **empty,
        # False without an API key: the steps were kept because nobody was asked, which is not a rejection.
        "steps_requested": bool(report["requests"] or metadata["ai_usage"]["calls"]),
        "steps_eligible": report["eligible"], "steps_accepted": report["accepted"], "steps_unchanged": report["unchanged"],
        "steps_fallback": report["fallback"], "step_fallback_reasons": dict(report["fallback_reasons"]),
        "steps_skipped": dict(report["skipped"]),
        "counter_mismatch": int(changed != report["accepted"]
                                or report["eligible"] != report["accepted"] + report["unchanged"] + report["fallback"]),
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
