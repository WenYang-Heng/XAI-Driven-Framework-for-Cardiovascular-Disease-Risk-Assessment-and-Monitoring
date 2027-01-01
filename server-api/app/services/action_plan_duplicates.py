"""Near-duplicate actions (ACTION_PLAN_V2_ENABLED). Design: docs/action-plan-generator-architecture.md §4.4.

Two actions are the same when they ask for the same thing in other words ("Take a walk after dinner" and "Stroll
after the evening meal"). Each action's title, first step and goal become a small signature: what it asks you to
do (action), when (timing cue), which foods and in which direction, and its remaining meaningful words. Words are
normalised with a short versioned synonym list. Deterministic: no model call.

Never equal: an action with no recognised verb, two actions that only share a factor or a generic cue ("set a
reminder", "track it"), different timing cues, opposite food directions or different foods.
"""

import re
from dataclasses import dataclass
from typing import Any

SYNONYMS_VERSION = "2027-01-01"

# Multi-word phrases first (longest wins), then single words. Values are canonical tokens.
PHRASES = {
    "evening meal": "dinner", "makan malam": "dinner", "night meal": "dinner",
    "midday meal": "lunch", "makan tengah hari": "lunch", "morning meal": "breakfast", "sarapan": "breakfast",
    "blood pressure": "bp", "home bp": "bp", "take the stairs": "stairs", "climb the stairs": "stairs",
    "instead of": "swap", "swap out": "swap", "cut down": "less", "cut back": "less", "lower in": "less",
    "quit smoking service": "mquit", "quit service": "mquit", "quitline": "mquit", "jomquit": "mquit",
    "go for": "", "have a": "", "take a": "",
}
WORDS = {
    "stroll": "walk", "strolls": "walk", "walking": "walk", "walks": "walk", "walked": "walk",
    "supper": "dinner", "dinnertime": "dinner", "lunchtime": "lunch",
    "reading": "measure", "readings": "measure", "measuring": "measure", "measurement": "measure", "monitor": "measure",
    # "check" stays itself: "book a BP check" is a visit, not home monitoring.
    "log": "record", "logging": "record", "write": "record", "note": "record",
    "reduce": "less", "fewer": "less", "cut": "less", "smaller": "less", "lighter": "less",
    "extra": "more", "add": "more", "increase": "more",
    "replace": "swap", "switch": "swap", "swapping": "swap", "swaps": "swap",
    "stretching": "stretch", "stretches": "stretch", "staircase": "stairs", "steps": "stairs",
    "cigarettes": "cigarette", "smoke": "cigarette", "smoking": "cigarette",
    "veg": "vegetable", "vegetables": "vegetable", "sayur": "vegetable", "ulam": "vegetable",
    "drinks": "drink", "drinking": "drink", "meals": "meal", "minutes": "minute", "mins": "minute",
}
# Canonical action words. GENERIC actions never make two cards the same on their own.
ACTIONS = {"walk", "stretch", "stairs", "cycle", "swim", "dance", "measure", "swap", "less", "more", "delay", "mquit",
           "sleep", "breathe", "stand", "ask", "book", "record", "remind", "plan", "track", "choose", "eat", "drink"}
GENERIC_ACTIONS = {"record", "remind", "plan", "track", "ask", "book", "choose", "eat", "drink"}
TIMING = {"breakfast", "lunch", "dinner", "morning", "evening", "night", "bedtime", "weekend", "work"}
FOODS = {"rice", "salt", "kuah", "sauce", "kicap", "sugar", "teh", "kopi", "sweet", "fried", "santan", "vegetable",
         "fruit", "water", "oats", "bread", "tempeh", "tofu", "fish", "egg", "noodle", "kuih", "nasi", "roti", "snack"}
DIRECTIONS = {"less", "more", "swap"}
STOPWORDS = {"a", "an", "the", "and", "or", "to", "of", "for", "your", "you", "this", "that", "with", "at", "on",
             "in", "after", "before", "each", "every", "per", "week", "day", "days", "one", "two", "three", "it",
             "is", "be", "do", "get", "try", "make", "start", "pick", "set", "use", "keep", "once", "twice",
             "time", "times", "minute", "session", "sessions", "home", "this", "next", "short", "easy", "small"}


@dataclass(frozen=True)
class Signature:
    actions: frozenset[str]
    timing: frozenset[str]
    foods: frozenset[str]
    direction: frozenset[str]
    words: frozenset[str]

    @property
    def informative(self) -> bool:
        return bool(self.actions - GENERIC_ACTIONS)


def _tokens(text: str) -> list[str]:
    text = re.sub(r"[^a-z0-9\s-]", " ", str(text or "").lower()).replace("-", " ")
    for phrase in sorted(PHRASES, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(phrase)}\b", f" {PHRASES[phrase]} ", text)
    tokens = []
    for word in text.split():
        word = WORDS.get(word, word)
        if word not in WORDS.values() and len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            word = WORDS.get(word[:-1], word[:-1])  # plain plurals
        tokens.append(word)
    return tokens


def signature(item: dict[str, Any], with_goal: bool = True) -> Signature:
    """The action's signature from its title, first step and (unless `with_goal` is False) its goal; never its
    examples or reason."""
    goal = item.get("goal") if isinstance(item.get("goal"), dict) else {}
    parts = [item.get("title"), item.get("next_step")] + ([item.get("target") or goal.get("target")] if with_goal else [])
    text = " ".join(str(part or "") for part in parts)
    tokens = _tokens(text)
    return Signature(
        actions=frozenset(token for token in tokens if token in ACTIONS),
        timing=frozenset(token for token in tokens if token in TIMING),
        foods=frozenset(token for token in tokens if token in FOODS),
        direction=frozenset(token for token in tokens if token in DIRECTIONS),
        words=frozenset(token for token in tokens if token not in STOPWORDS and token not in ACTIONS | TIMING and not token.isdigit()),
    )


def same_action(first: dict[str, Any], second: dict[str, Any], with_goal: bool = True) -> bool:
    """True when two cards ask for the same thing in other words (see the module docstring for what never counts).
    `with_goal=False` compares only title and first step: a swap keeps its goal, so only those may change."""
    if (first.get("pillar") or "") != (second.get("pillar") or ""):
        return False
    a, b = signature(first, with_goal), signature(second, with_goal)
    shared = (a.actions & b.actions) - GENERIC_ACTIONS
    if not a.informative or not b.informative or not shared:
        return False
    if a.timing and b.timing and not a.timing & b.timing:
        return False
    if a.direction and b.direction and not a.direction & b.direction:
        return False
    if a.foods and b.foods and not a.foods & b.foods:
        return False
    if a.foods != b.foods and (a.foods or b.foods) and not (a.foods & b.foods):
        return False  # one names a food, the other a different or no food: different actions
    distinctive = (a.words & b.words) | (a.foods & b.foods) | (a.timing & b.timing)
    return bool(distinctive) or (a.actions == b.actions and a.timing == b.timing)


def duplicates_of(item: dict[str, Any], others: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [other for other in others if other is not item and same_action(item, other)]
