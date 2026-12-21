"""Malaysian food swaps for diet actions, filtered to the user's risk factors and diets."""

import json
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

SWAPS_PATH = Path(__file__).resolve().parent.parent / "data" / "malaysian_food_swaps.json"

# What each flagged factor makes relevant in food choices.
FACTOR_FOCUS = {
    "blood_pressure": ("high_sodium",),
    "cholesterol": ("high_sat_fat",),
    "glucose": ("high_sugar",),
    "weight": ("portion", "high_sugar", "high_sat_fat"),
}
# Used when no diet-related factor is flagged (general healthy eating).
GENERAL_FOCUS = ("high_sodium", "high_sugar", "portion")


@lru_cache(maxsize=1)
def all_swaps() -> list[dict[str, Any]]:
    with SWAPS_PATH.open(encoding="utf-8") as file:
        return json.load(file)["swaps"]


def diet_focus(factor_keys: list[str]) -> list[str]:
    focus = [tag for key in factor_keys for tag in FACTOR_FOCUS.get(key, ())]
    return list(dict.fromkeys(focus)) or list(GENERAL_FOCUS)


def select_food_swaps(
    factor_keys: list[str], diets: list[str] | None = None, limit: int = 8, exclude: Callable[[dict[str, Any]], bool] | None = None
) -> list[dict[str, Any]]:
    """The most relevant swaps: every listed diet must be supported, ranked by how many focus areas match.

    `exclude` (V2): swaps it returns True for (a blocked food on either side, too long for a card) are left out
    before ranking, so the limit is filled with usable swaps. Ties keep file order, so the result is deterministic.
    """
    focus = diet_focus(factor_keys)
    required = set(diets or [])
    scored = []
    for index, swap in enumerate(all_swaps()):
        tags = set(swap["tags"])
        if not required <= tags or (exclude and exclude(swap)):
            continue
        score = sum(1 for tag in focus if tag in tags)
        if score:
            # Weight the first focus area (the most important factor) a little higher.
            scored.append((score + (0.5 if focus[0] in tags else 0), -index, swap))
    scored.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    return [
        {key: swap[key] for key in ("instead_of", "try", "why_tag")}
        for _, _, swap in scored[:limit]
    ]


def swap_text(swap: dict[str, Any]) -> str:
    """A swap as one card example, e.g. "Teh kurang manis instead of teh tarik"."""
    return f"{swap['try']} instead of {swap['instead_of'].lower()}"


def swap_examples(
    factor_keys: list[str], diets: list[str] | None = None, limit: int = 4, exclude: Callable[[dict[str, Any]], bool] | None = None
) -> list[str]:
    """Short card-ready examples, e.g. "Teh kurang manis instead of teh tarik"."""
    return [swap_text(swap) for swap in select_food_swaps(factor_keys, diets, limit, exclude)]
