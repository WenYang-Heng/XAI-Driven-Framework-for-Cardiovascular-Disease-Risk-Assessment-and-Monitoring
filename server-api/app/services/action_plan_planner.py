"""Deterministic action-plan planner (phase C2): code decides every item, the AI will only write its text (C3).

plan_items() returns one PlannedItem per action, in plan order:
1. The skeleton comes from compose_template_items (the same selection as the template plan): pillars, SHAP
   order, start small, item cap, required habits, the doctor's topics, food limits and locked items.
2. Risk drivers left without an item are merged into a compatible item (`also_covers`), so a patient with
   many drivers still gets an action for each without going over the item cap.
3. Each barrier the patient picked goes to an item in its best pillar, with a behaviour change technique
   (BCT Taxonomy v1) as the hint for how that item should handle it.
4. Each item the AI may write gets its own guideline excerpts (one query per item, cached like the AI calls)
   and its own allowed numbers.

Nothing here calls the AI or the database. Not yet used by generate_action_plan (phase C4).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.services import action_plan_ai_service
from app.services.action_plan_factors import (
    RiskFactor,
    bp_follow_up,
    ordered_factors,
    personal_terms,
    shap_drivers,
    without_excluded,
)
from app.services.action_plan_fallback_service import compose_template_items
from app.services.action_plan_grounding import v2_enabled
from app.services.action_plan_lifestyle import TOPICS, lifestyle_topics
from app.services.action_plan_pillars import PILLARS, allowed_pillars
from app.services.action_plan_quality import allowed_numbers
from app.services.action_plan_usefulness import ai_writable
from app.services.food_swaps import select_food_swaps
from app.services.guideline_sources import MALAYSIAN_SOURCE_IDS

# Most drivers one item may take on besides its own factor (more would make the action unfocused).
MAX_ALSO_COVERS = 2
# Items never used to carry another driver: the high-risk check-up and the missing-values habit.
NOT_MERGE_TARGETS = frozenset({"high_risk", "missing_inputs"})
# For a driver without an item: which items fit it best, most natural first. Any other item in one of the
# driver's pillars comes after these.
MERGE_PREFERENCES: dict[str, tuple[str, ...]] = {
    "blood_pressure": ("weight", "glucose", "cholesterol", "healthy_plate", "general"),
    "cholesterol": ("weight", "glucose", "blood_pressure", "healthy_plate", "fish", "general"),
    "glucose": ("weight", "cholesterol", "blood_pressure", "healthy_plate", "general"),
    "weight": ("activity", "glucose", "cholesterol", "healthy_plate", "blood_pressure", "sitting", "strength", "general"),
    "activity": ("weight", "sitting", "strength", "general"),
    "smoking": ("alcohol", "stress", "blood_pressure", "general"),
    "alcohol": ("smoking", "stress", "blood_pressure", "sleep", "general"),
}
# Factors whose items may quote the blood pressure follow-up timing.
BP_KEYS = frozenset({"blood_pressure", "bp_urgent", "high_risk"})

Search = Callable[[dict[str, str], int, Any], dict[str, list[dict[str, Any]]]]


@dataclass
class PlannedItem:
    slot_id: str
    factor_key: str
    pillar: str
    also_covers: list[str]
    priority: str
    # The goal, decided here (the AI describes it, never changes it).
    target_size: str
    sessions_per_week: int
    suggested_days: list[str]
    # The barrier this item handles and how (BCT hint); None when the patient picked no barrier for it.
    barrier: str | None
    technique_hint: str | None
    excerpts: list[dict[str, Any]]
    numbers_allowed: set[str]
    # The patient's own values for factor_key and every also_covers driver.
    personal_terms: list[str]
    # The vetted template (or the doctor's item): default text, and the fallback if the AI's text fails.
    template: dict[str, Any]
    locked: bool
    ai_writable: bool
    # More barriers than items: the extra ones this item also handles ({barrier, technique_hint}).
    extra_barriers: list[dict[str, str]] = field(default_factory=list)

    @property
    def covered_keys(self) -> list[str]:
        return [self.factor_key, *self.also_covers]

    @property
    def barriers(self) -> list[str]:
        return ([self.barrier] if self.barrier else []) + [entry["barrier"] for entry in self.extra_barriers]

    def summary(self) -> dict[str, Any]:
        """For plan metadata: keys and codes only, no text."""
        return {
            "slot_id": self.slot_id,
            "factor_key": self.factor_key,
            "pillar": self.pillar,
            "also_covers": list(self.also_covers),
            "barriers": self.barriers,
            "locked": self.locked,
            "ai_writable": self.ai_writable,
            "excerpts": len(self.excerpts),
        }


def plan_items(
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None,
    constraints: Any,
    carried: list[dict[str, Any]] | None = None,
    search: Search | None = None,
) -> list[PlannedItem]:
    """Every action of the plan, decided by rules. `search` (labels -> query) defaults to the cached guideline
    retrieval; tests pass a stub."""
    preferences = preferences or {}
    skeleton = compose_template_items(assessment, assessment_input, preferences, constraints, carried)
    planned = [_planned(index, item) for index, item in enumerate(skeleton, start=1)]
    factors = factors_by_key(assessment, assessment_input, preferences, constraints)
    merge_drivers(planned, assessment, factors)
    assign_barriers(planned, constraints)
    for item in planned:
        item.personal_terms = list(dict.fromkeys(
            term for key in item.covered_keys for term in personal_terms(key, assessment, assessment_input)
        ))
    attach_sources(planned, assessment_input, factors, constraints, search or action_plan_ai_service._search_guidelines, preferences)
    return planned


def _planned(index: int, item: dict[str, Any]) -> PlannedItem:
    goal = item.get("goal") if isinstance(item.get("goal"), dict) else {}
    return PlannedItem(
        slot_id=f"slot_{index}",
        factor_key=str(item.get("factor_key") or "general"),
        pillar=str(item.get("pillar") or "habits"),
        also_covers=list(item.get("also_covers") or []),
        priority=str(item.get("priority") or "medium"),
        target_size=str(item.get("target") or goal.get("target") or ""),
        sessions_per_week=int(item.get("sessions_per_week") or goal.get("sessions_per_week") or 1),
        suggested_days=list(item.get("suggested_days") or goal.get("suggested_days") or []),
        barrier=None,
        technique_hint=None,
        excerpts=[],
        numbers_allowed=set(),
        personal_terms=[],
        template=dict(item),
        locked=bool(item.get("locked")),
        ai_writable=ai_writable(item),
    )


def factors_by_key(
    assessment: dict[str, Any], assessment_input: dict[str, Any], preferences: dict[str, Any], constraints: Any
) -> dict[str, RiskFactor]:
    """Everyday topics and the flagged factors the doctor did not exclude, by key."""
    factors = {topic.key: topic for topic in TOPICS.values()}
    factors.update({topic.key: topic for topic in lifestyle_topics(assessment_input, preferences, constraints)})
    factors.update({factor.key: factor for factor in without_excluded(ordered_factors(assessment, assessment_input), constraints)})
    return factors


def merge_drivers(planned: list[PlannedItem], assessment: dict[str, Any], factors: dict[str, RiskFactor]) -> None:
    """Give every flagged SHAP driver an item: a driver no item covers joins the most compatible item that the
    AI may write, in one of the driver's pillars (`also_covers`). Drivers the patient does not have flagged, or
    whose pillars are all closed (no exercise), stay uncovered."""
    flagged = {key for key in factors if key not in TOPICS}
    for driver in shap_drivers(assessment):
        if driver not in flagged or any(driver in item.covered_keys for item in planned):
            continue
        preferences = MERGE_PREFERENCES.get(driver, ())
        candidates = [
            (position, item) for position, item in enumerate(planned)
            if item.ai_writable and item.factor_key not in NOT_MERGE_TARGETS
            and item.pillar in allowed_pillars(driver) and len(item.also_covers) < MAX_ALSO_COVERS
        ]
        if not candidates:
            continue

        def fit(entry: tuple[int, PlannedItem]) -> tuple[int, int, int]:
            position, item = entry
            rank = preferences.index(item.factor_key) if item.factor_key in preferences else len(preferences)
            return (rank, len(item.also_covers), position)

        _, chosen = min(candidates, key=fit)
        chosen.also_covers.append(driver)


def _technique_hint(tactic: Any, nth: int = 0) -> str | None:
    techniques = list(getattr(tactic, "techniques", None) or [])
    if not techniques:
        return None
    technique = techniques[nth % len(techniques)]
    return f"{technique.name} (BCT {technique.bct}): {technique.hint}"


def assign_barriers(planned: list[PlannedItem], constraints: Any) -> None:
    """Every barrier the patient picked goes to one item: the first free item the AI may write in the barrier's
    best pillar (one that already tackles it first), then any free item. With more barriers than items, the
    extra ones go to the items with the fewest. The doctor's locked items are never given a barrier."""
    # Most constrained first: a barrier with few best pillars (e.g. cost: diet, exercise) is placed before a broad
    # one takes the only item in its pillar. Ties keep the patient's order.
    tactics = sorted(getattr(constraints, "barriers", None) or [], key=lambda tactic: len(tactic.best_pillars or PILLARS))
    open_items = [item for item in planned if not item.locked]
    if not tactics or not open_items:
        return
    writable = [item for item in open_items if item.ai_writable]
    for tactic in tactics:
        pillars = [pillar for pillar in tactic.best_pillars if pillar in PILLARS] or list(PILLARS)
        free = [item for item in writable if item.barrier is None]
        chosen = None
        for pillar in pillars:
            in_pillar = [item for item in free if item.pillar == pillar]
            already = [item for item in in_pillar if tactic.barrier in (item.template.get("helps_with") or [])]
            chosen = (already or in_pillar or [None])[0]
            if chosen is not None:
                break
        chosen = chosen or (free[0] if free else None)
        chosen = chosen or next((item for item in open_items if item.barrier is None), None)
        if chosen is not None:
            chosen.barrier = tactic.barrier
            chosen.technique_hint = _technique_hint(tactic)
            continue
        pool = writable or open_items
        overflow = min(pool, key=lambda item: (len(item.extra_barriers), planned.index(item)))
        overflow.extra_barriers.append({"barrier": tactic.barrier, "technique_hint": _technique_hint(tactic, 1) or ""})


def _query(item: PlannedItem, factors: dict[str, RiskFactor]) -> str:
    queries = [factors[key].guideline_query for key in item.covered_keys if key in factors]
    return "; ".join(dict.fromkeys(queries)) or action_plan_ai_service.GENERAL_GUIDELINE_QUERY


def attach_sources(
    planned: list[PlannedItem],
    assessment_input: dict[str, Any],
    factors: dict[str, RiskFactor],
    constraints: Any,
    search: Search,
    preferences: dict[str, Any] | None = None,
) -> None:
    """Guideline excerpts and allowed numbers for every item the AI may write (one retrieval call, one query per
    item). Refs (G1, G2 ...) are numbered across the plan; the same passage keeps one ref."""
    writable = [item for item in planned if item.ai_writable]
    queries = {item.slot_id: _query(item, factors) for item in writable}
    hits = search(queries, action_plan_ai_service.EXCERPTS_PER_FACTOR, MALAYSIAN_SOURCE_IDS) if queries else {}
    refs: dict[str, str] = {}
    for item in writable:
        excerpts = []
        for hit in hits.get(item.slot_id, []):
            key = str(hit.get("id") or hit.get("content"))
            ref = refs.setdefault(key, f"G{len(refs) + 1}")
            excerpts.append({
                "ref": ref,
                "source": hit.get("source_name"),
                "page": hit.get("page"),
                "section": hit.get("topic") or "",
                "text": hit.get("content") or "",
            })
        item.excerpts = excerpts
        item.numbers_allowed = slot_numbers(item, assessment_input, factors, constraints, preferences)


TEMPLATE_TEXT_FIELDS = ("title", "reason", "timeframe", "next_step", "barrier_plan", "measure", "target")


def slot_numbers(
    item: PlannedItem,
    assessment_input: dict[str, Any],
    factors: dict[str, RiskFactor],
    constraints: Any,
    preferences: dict[str, Any] | None = None,
) -> set[str]:
    """Numbers this item may use: from its own excerpts, the patient's values (personal terms and factor details), its goal,
    its vetted template's text, the food swaps offered for diet items, the follow-up timing for blood pressure
    items and the exercise limits for exercise items. Unlike the legacy generator, not every number in the
    guideline corpus."""
    sources: list[Any] = [excerpt["text"] for excerpt in item.excerpts]
    # The patient's own values the AI is asked to quote (e.g. "62%" for the estimate, "145/92").
    sources += list(item.personal_terms)
    sources += [item.template.get(field) or "" for field in TEMPLATE_TEXT_FIELDS]
    sources += list(item.template.get("specific_examples") or [])
    if item.pillar == "diet":
        swaps = select_food_swaps(item.covered_keys, (preferences or {}).get("diets") or [], limit=8)
        sources += [f"{swap['instead_of']} {swap['try']}" for swap in swaps]
    sources += [factors[key].detail for key in item.covered_keys if key in factors]
    sources += [item.target_size, str(item.sessions_per_week)]
    if BP_KEYS & set(item.covered_keys):
        sources.append(bp_follow_up(assessment_input) or "")
    exercise = getattr(constraints, "exercise", None)
    if item.pillar == "exercise" and exercise is not None:
        sources += [exercise.max_minutes_per_session, exercise.max_sessions_per_week, exercise.weekly_target_minutes]
    return allowed_numbers(*sources)


# ---------- Merging the AI's text (C3/C4) ----------

SLOT_KEY = "_slot_id"  # carried on item dicts while a slots plan is assembled; dropped by the item model


def merge_text(item: PlannedItem, text: dict[str, Any] | None) -> dict[str, Any]:
    """The planned item as a plan item: the AI's text on the planned structure, or the vetted template.

    The structure always comes from the plan: factor_key, pillar, priority, goal (target size, sessions, days),
    locked. With the AI's text, helps_with is the planned barriers and also_covers the merged drivers (the AI was
    asked to cover them); a template keeps its own helps_with and covers only its own factor.
    """
    merged = {**item.template, SLOT_KEY: item.slot_id}
    if text is None or not item.ai_writable:
        # V2: the template keeps the drivers the allocation merged into it (each with its phrase on the card).
        merged["also_covers"] = list(item.template.get("also_covers") or []) if v2_enabled() else []
        return merged
    for field in ("title", "factor", "difficulty", "reason", "timeframe", "next_step", "barrier_plan", "measure"):
        merged[field] = text[field]
    merged["specific_examples"] = [example for example in text["specific_examples"] if example.strip()][:4]
    merged["guideline_sources"] = text.get("guideline_sources") or []
    merged.update(
        target=item.target_size if v2_enabled() else text["target"],
        factor_key=item.factor_key,
        pillar=item.pillar,
        priority=item.priority,
        sessions_per_week=item.sessions_per_week,
        suggested_days=list(item.suggested_days),
        helps_with=item.barriers,
        also_covers=list(item.also_covers),
        source="ai",
        template_id=None,
        locked=False,
    )
    if v2_enabled():
        # The checklist lines the allocation put on this card stay on it, first (the AI writes the rest).
        from app.services.action_plan_allocation import carry_embedded

        carry_embedded(item.template, merged, list(item.also_covers))
        merged["_foreign_refs"] = list(text.get("_foreign_refs") or [])
    return merged


def planned_from_item(
    item: dict[str, Any],
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None,
    constraints: Any,
    search: Search | None = None,
) -> PlannedItem:
    """One saved plan item as a PlannedItem (for a swap): same factor, pillar, goal, barriers and also_covers,
    with fresh excerpts and numbers. `item` is a decorated plan item (goal, helps_with, also_covers)."""
    preferences = preferences or {}
    goal = item.get("goal") or {}
    template = {
        **{field: item.get(field) for field in (*TEMPLATE_TEXT_FIELDS, "specific_examples", "priority", "factor", "difficulty")},
        "target": goal.get("target") or item.get("title") or "",
        "sessions_per_week": goal.get("sessions_per_week") or 1,
        "suggested_days": goal.get("suggested_days") or [],
        "factor_key": item.get("factor_key") or "general",
        "pillar": item.get("pillar") or "habits",
        "helps_with": list(item.get("helps_with") or []),
        "also_covers": list(item.get("also_covers") or []),
        "source": item.get("source") or "ai",
        "locked": bool(item.get("locked")),
        "template_id": item.get("template_id"),
    }
    planned = _planned(1, template)
    planned.slot_id = "slot_1"
    tactics = {tactic.barrier: tactic for tactic in getattr(constraints, "barriers", None) or []}
    barriers = [barrier for barrier in template["helps_with"] if barrier in tactics]
    if barriers:
        planned.barrier, planned.technique_hint = barriers[0], _technique_hint(tactics[barriers[0]])
        planned.extra_barriers = [{"barrier": barrier, "technique_hint": _technique_hint(tactics[barrier], 1) or ""} for barrier in barriers[1:]]
    planned.personal_terms = list(dict.fromkeys(
        term for key in planned.covered_keys for term in personal_terms(key, assessment, assessment_input)
    ))
    factors = factors_by_key(assessment, assessment_input, preferences, constraints)
    planned.ai_writable = True
    attach_sources([planned], assessment_input, factors, constraints, search or action_plan_ai_service._search_guidelines, preferences)
    return planned
