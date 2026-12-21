"""Checks for paired synthetic plan evaluations."""

from scripts.eval_rules import item_texts


def goal_signature(item: dict) -> tuple:
    """Ignore new database IDs and progress. Preserve ordering, including repeated factors."""
    return (item["factor_key"], item["pillar"], item.get("goal"), item.get("also_covers", []),
            item.get("locked", False), item_texts(item) if item.get("locked") else None)


def regeneration_metrics(before: list[dict], after: list[dict]) -> dict[str, int]:
    from app.services.action_plan_usefulness import ai_writable

    # Until the writer reports fallback reasons, retained steps are an observable proxy.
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
