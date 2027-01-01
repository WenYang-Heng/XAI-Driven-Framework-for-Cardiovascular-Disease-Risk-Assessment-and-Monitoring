"""Keep the saved goals on "New plan" (ACTION_PLAN_V2_ENABLED). Design: docs/action-plan-generator-architecture.md
§4.5 (Commit 5) and the eligibility contract in PLAN.md.

Every new V2 plan stores `plan_key`: a versioned SHA-256 key over canonical JSON of everything that decides the
plan (assessment and card version, validated answers, effective limits, the doctor's instructions and their
revision, the rules/evidence/generator revision). An explicit regeneration whose key equals the latest plan's,
and whose saved structure is valid and still safe, reuses that plan's actions in their saved order: same goals,
merged drivers, locks and wording, fresh ids, a new unreviewed plan. Anything else takes the normal
planning path, with the reason recorded. Then only the first steps may vary (action_plan_steps, Commit 6). The saved structure is checked raw, before any helper could repair it.
"""

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.models import ActionPlanPreferences
from app.services.action_plan_goals import WEEK_ORDER, tidy_goal
from app.services.action_plan_pillars import FACTOR_PILLARS, PILLARS, allowed_pillars
from app.services.lab_units import in_mmol

KEY_VERSION = 1
# Bump when templates, allocation or checks change what a plan would contain for the same inputs.
GENERATOR_REVISION = "sourced-only-2027-01-01"
_CONFIG = Path(__file__).resolve().parent.parent / "config"
CONTENT_FIELDS = ("title", "priority", "factor", "difficulty", "reason", "timeframe", "specific_examples", "next_step",
                  "barrier_plan", "measure", "source", "locked")


def rules_version() -> str:
    digest = hashlib.sha256(GENERATOR_REVISION.encode("utf-8"))
    for name in ("action_plan_rules.yaml", "action_plan_evidence.yaml"):
        digest.update((_CONFIG / name).read_bytes())
    return digest.hexdigest()[:16]


def _canonical(value: Any) -> Any:
    """Sorted object keys; lists treated as sets: unique and sorted (a repeated diet repeats its terms in the limits)."""
    if isinstance(value, dict):
        return {str(key): _canonical(item) for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))}
    if isinstance(value, (list, tuple, set, frozenset)):
        unique = {json.dumps(_canonical(item), sort_keys=True, default=str): _canonical(item) for item in value}
        return [unique[text] for text in sorted(unique)]
    return value


def canonical_preferences(preferences: dict[str, Any] | None) -> dict[str, Any]:
    """The validated answers with defaults; diets and barriers as sorted unique lists; unknown stays None."""
    answers = ActionPlanPreferences(**(preferences or {})).model_dump()
    for field in ("diets", "main_barriers"):
        answers[field] = sorted(set(answers.get(field) or []))
    return _canonical(answers)


def plan_key(
    assessment: dict[str, Any],
    preferences: dict[str, Any] | None,
    constraints: Any,
    directive_snapshot: dict[str, Any] | None,
    card_version: str | None,
) -> str:
    payload = {
        "key_version": KEY_VERSION,
        "assessment_id": assessment.get("assessment_id"),
        "card_version": card_version or "not_a_score_card",
        "preferences": canonical_preferences(preferences),
        # The limits, without their display text (`why`: wording built from the answers already in this key).
        "limits": _canonical(constraints.model_dump(exclude={"why": True, "doctor": {"why"}})),
        # The revision (updated_at) and the content: a changed or deleted instruction changes the key.
        "directive": _canonical(directive_snapshot) if directive_snapshot else "none",
        "rules_version": rules_version(),
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _valid_goal(goal: Any, session_cap: int) -> bool:
    if not isinstance(goal, dict) or set(goal) != {"target", "sessions_per_week", "suggested_days"}:
        return False
    target, sessions, days = goal["target"], goal["sessions_per_week"], goal["suggested_days"]
    if not isinstance(target, str) or not target.strip() or isinstance(sessions, bool) or not isinstance(sessions, int):
        return False
    if not 1 <= sessions <= 7 or not isinstance(days, list) or any(day not in WEEK_ORDER for day in days) or len(set(days)) != len(days):
        return False
    return tidy_goal(target, sessions, days, session_cap) == goal  # nothing a helper would have to repair


def reusable_items(
    previous: dict[str, Any] | None,
    key: str,
    session_cap: Callable[[dict[str, Any]], int],
    barriers: set[str],
) -> tuple[list[dict[str, Any]] | None, str]:
    """(items in saved order as plan-item dicts, "reused") when the latest plan can be reused, else (None, reason).

    `previous` is the raw stored plan (rows and generation_metadata, not decorated). Safety and duty checks against
    the current limits are the caller's (they need the assessment); this checks the key and the saved structure.
    """
    if not previous:
        return None, "no_previous_plan"
    metadata = previous.get("generation_metadata")
    if not isinstance(metadata, dict) or not metadata.get("action_plan_v2"):
        return None, "not_a_v2_plan"
    if metadata.get("plan_key_version") != KEY_VERSION or not metadata.get("plan_key"):
        return None, "no_plan_key"
    if metadata["plan_key"] != key:
        return None, "inputs_changed"
    if metadata.get("v2_complete") is not True:
        return None, "incomplete_plan"
    rows = previous.get("items") or []
    item_meta = metadata.get("item_meta")
    ids = [str(row.get("action_item_id")) for row in rows]
    if not rows or not isinstance(item_meta, dict) or len(set(ids)) != len(ids) or set(ids) != set(map(str, item_meta)):
        return None, "items_and_metadata_differ"
    order = [str(item_id) for item_id in metadata.get("item_order") or []]
    position = {item_id: index for index, item_id in enumerate(order)}
    rows = sorted(rows, key=lambda row: position.get(str(row.get("action_item_id")), len(position)))

    items = []
    for row in rows:
        extra = item_meta[str(row["action_item_id"])]
        if not isinstance(extra, dict):
            return None, "invalid_item_metadata"
        factor_key, pillar, locked = extra.get("factor_key"), extra.get("pillar"), bool(row.get("locked"))
        if not isinstance(factor_key, str) or (factor_key not in FACTOR_PILLARS and factor_key != "general"):
            return None, "unknown_factor"
        if pillar not in PILLARS or (not locked and pillar not in allowed_pillars(factor_key)):
            return None, "invalid_pillar"
        if locked and row.get("source") != "doctor":
            return None, "lock_without_doctor"
        also = extra.get("also_covers") or []
        if not isinstance(also, list) or len(also) > 4 or any(key_ not in FACTOR_PILLARS for key_ in also):
            return None, "invalid_merged_drivers"
        helps = extra.get("helps_with") or []
        if not locked and not set(helps) <= barriers:
            return None, "invalid_barriers"
        candidate = {**{field: in_mmol(row.get(field)) for field in CONTENT_FIELDS}, "factor_key": factor_key, "pillar": pillar,
                     "template_id": extra.get("template_id")}
        if not _valid_goal(extra.get("goal"), session_cap(candidate)):
            return None, "invalid_goal"
        if not all(isinstance(row.get(field), str) and row.get(field).strip() for field in ("title", "next_step")):
            return None, "missing_text"
        goal = extra["goal"]
        items.append({
            **candidate,
            "specific_examples": list(row.get("specific_examples") or []),
            "status": "not_started",
            "locked": locked,
            "target": goal["target"],
            "sessions_per_week": goal["sessions_per_week"],
            "suggested_days": list(goal["suggested_days"]),
            "helps_with": list(helps),
            "also_covers": list(also),
            "guideline_sources": list(extra.get("guideline_sources") or []),
            # Who wrote the first step, when it isn't the action's own author (action_plan_steps).
            **({"step_source": "ai"} if extra.get("step_source") == "ai" else {}),
        })
    return items, "reused"


def goal_signature(item: dict[str, Any]) -> tuple:
    """What must not change on reuse: factor, pillar, exact goal, merged drivers, lock and the locked wording.
    Ids, status and other lifecycle fields are left out. `item` is a decorated plan item."""
    goal = item.get("goal") or {}
    locked = bool(item.get("locked"))
    return (item.get("factor_key"), item.get("pillar"), goal.get("target"), goal.get("sessions_per_week"),
            tuple(goal.get("suggested_days") or []), tuple(item.get("also_covers") or []), locked,
            tuple((field, json.dumps(item.get(field), default=str)) for field in CONTENT_FIELDS) if locked else None)
