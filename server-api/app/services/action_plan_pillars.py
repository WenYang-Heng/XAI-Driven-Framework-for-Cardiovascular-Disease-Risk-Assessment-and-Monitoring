"""The three pillars every action plan is organised into: Exercise, Diet and Habits.

Each flagged risk factor maps to the pillar(s) it can produce items for. A factor with two pillars
(weight, blood pressure) may produce one item in each, e.g. blood pressure -> a lower-salt diet item and a
home BP monitoring habit.
"""

from collections.abc import Callable
from typing import Any, Literal

Pillar = Literal["exercise", "diet", "habits"]
MAX_ITEMS = 6
PILLARS: tuple[Pillar, ...] = ("exercise", "diet", "habits")

FACTOR_PILLARS: dict[str, tuple[Pillar, ...]] = {
    "activity": ("exercise",),
    "weight": ("exercise", "diet"),
    "cholesterol": ("diet",),
    "glucose": ("diet",),
    "blood_pressure": ("diet", "habits"),
    "smoking": ("habits",),
    "alcohol": ("habits",),
    "missing_inputs": ("habits",),
    "high_risk": ("habits",),
    # Added by the constraints layer when exercise is restricted: "ask your doctor which activity is safe".
    "activity_safety": ("habits",),
    # Added when blood pressure is very high (no exercise): "see your doctor soon about your blood pressure".
    "bp_urgent": ("habits",),
    # Fixed medicine habit (template only) when the user takes prescribed medicine.
    "medicine_adherence": ("habits",),
    # Everyday topics (action_plan_lifestyle), offered after the flagged factors when there is room.
    "healthy_plate": ("diet",),
    "fish": ("diet",),
    "strength": ("exercise",),
    "sitting": ("exercise",),
    "sleep": ("habits",),
    "stress": ("habits",),
    # Prevention items not tied to one factor can fill whichever pillar would otherwise be empty.
    "general": PILLARS,
}


def allowed_pillars(factor_key: str) -> tuple[Pillar, ...]:
    return FACTOR_PILLARS.get(factor_key, PILLARS)


def default_pillar(factor_key: str) -> Pillar:
    """Pillar for an item that has none (legacy plans): the factor's first pillar, else habits."""
    pillars = FACTOR_PILLARS.get(factor_key)
    return pillars[0] if pillars and factor_key != "general" else "habits"


def resolve_pillar(factor_key: str, pillar: str | None) -> Pillar:
    """The item's pillar if it is valid for its factor, otherwise the factor's default."""
    if pillar in allowed_pillars(factor_key):
        return pillar  # type: ignore[return-value]
    return default_pillar(factor_key)


def candidate_pool(
    items: list[dict[str, Any]],
    closed_pillars: set[str] | frozenset[str],
    top_up: Callable[[Pillar], dict[str, Any] | None],
) -> list[dict[str, Any]]:
    """Copies of the items a plan can choose from: duplicate titles dropped, each pillar checked against its factor
    (the doctor's locked items keep theirs), closed pillars left out, and an empty open pillar topped up."""
    pool: list[dict[str, Any]] = []
    titles: set[str] = set()
    for item in items:
        title = str(item.get("title", "")).strip().lower()
        if title in titles:
            continue
        titles.add(title)
        factor_key = item.get("factor_key") or "general"
        if item.get("locked"):
            pillar = item.get("pillar") or resolve_pillar(factor_key, None)
            # Acute safety still wins: a doctor's exercise item is left out while exercise is off (BP >= 180/110).
            if pillar not in closed_pillars:
                pool.append({**item, "factor_key": factor_key, "pillar": pillar})
            continue
        pillar = resolve_pillar(factor_key, item.get("pillar"))
        if pillar not in closed_pillars:
            pool.append({**item, "factor_key": factor_key, "pillar": pillar})

    for pillar in PILLARS:
        if pillar not in closed_pillars and not any(item["pillar"] == pillar for item in pool):
            extra = top_up(pillar)
            if extra and extra.get("pillar", pillar) not in closed_pillars:
                pool.append({**extra, "pillar": pillar, "factor_key": extra.get("factor_key") or "general"})
    return pool


def compose_plan(
    items: list[dict[str, Any]],
    factor_rank: dict[str, int],
    start_small: bool,
    top_up: Callable[[Pillar], dict[str, Any] | None],
    max_items: int = MAX_ITEMS,
    required_keys: set[str] | frozenset[str] = frozenset(),
    closed_pillars: set[str] | frozenset[str] = frozenset(),
) -> list[dict[str, Any]]:
    """Choose and order a plan's items so every open pillar is covered.

    `closed_pillars` must stay empty (exercise when blood pressure is very high): their items are dropped and
    they are not topped up.

    - Each item's pillar is checked against its factor (an invalid one is replaced by the factor's default).
    - A pillar with no item is filled with `top_up(pillar)` (a vetted template).
    - start_small -> exactly one item per pillar; otherwise one per pillar first, then required items, then
      the next most important items, up to `max_items`.
    - Items whose factor_key is in `required_keys` (required habits, e.g. home BP check) are chosen before
      other items in their pillar.
    - Items with `locked` set (the doctor's items) are always kept, as written (pillar not re-checked), and count
      for their pillar; caps and start_small never drop them. Only a closed pillar drops them.
    - Final order follows `factor_rank` (high risk first, then SHAP drivers); untied items keep input order.
    """
    pool = candidate_pool(items, closed_pillars, top_up)
    position = {id(item): index for index, item in enumerate(pool)}

    def order(item: dict[str, Any]) -> tuple[int, int]:
        return (factor_rank.get(item["factor_key"], len(factor_rank)), position[id(item)])

    ranked = sorted(pool, key=order)
    # Selection order: required items first, then by importance.
    by_need = sorted(pool, key=lambda item: (item["factor_key"] not in required_keys, *order(item)))
    selected = [item for item in by_need if item.get("locked")]
    for pillar in PILLARS:
        if not any(item["pillar"] == pillar for item in selected):
            first = next((item for item in by_need if item["pillar"] == pillar), None)
            if first is not None:
                selected.append(first)
    if not start_small:
        for item in by_need:
            if len(selected) >= max_items or item["factor_key"] not in required_keys:
                break
            if all(item is not chosen for chosen in selected):
                selected.append(item)
        for item in ranked:
            if len(selected) >= max_items:
                break
            if all(item is not chosen for chosen in selected):
                selected.append(item)
    return sorted(selected, key=order)
