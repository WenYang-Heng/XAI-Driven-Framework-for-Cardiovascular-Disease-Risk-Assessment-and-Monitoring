"""Must / must-not rules for the action-plan evaluation (scripts/eval_action_plans.py).

Each rule checks a finished plan as the API returns it: items with title, text fields, goal, factor_key,
pillar, source and locked. A case's `must` rules have to hold; its `must_not` rules must not hold.
Descriptions name the rule only, never plan text, so they are safe to write to the results CSV.
"""

import re
from dataclasses import dataclass
from typing import Any

TEXT_FIELDS = ("title", "reason", "timeframe", "next_step", "barrier_plan", "measure")
PILLARS = ("exercise", "diet", "habits")


def item_texts(item: dict[str, Any]) -> list[str]:
    goal = item.get("goal") if isinstance(item.get("goal"), dict) else {}
    texts = [str(item.get(field) or "") for field in TEXT_FIELDS]
    texts += [str(example or "") for example in item.get("specific_examples") or []]
    texts.append(str(goal.get("target") or item.get("target") or ""))
    return texts


def covered_keys(item: dict[str, Any]) -> set[str]:
    return {str(item.get("factor_key") or "general"), *(str(key) for key in item.get("also_covers") or [])}


class Rule:
    def check(self, plan: dict[str, Any]) -> bool:
        raise NotImplementedError

    def describe(self) -> str:
        raise NotImplementedError

    def __repr__(self) -> str:
        return self.describe()


def _pillar(value: str | None) -> str | None:
    if value is None:
        return None
    pillar = value.strip().lower()
    if pillar not in PILLARS:
        raise ValueError(f"unknown pillar {value!r}")
    return pillar


@dataclass(frozen=True)
class HasFactor(Rule):
    """An item for `key` (its factor_key or also_covers), optionally in `pillar`. key="any": any factor."""

    key: str
    pillar: str | None = None

    def check(self, plan: dict[str, Any]) -> bool:
        pillar = _pillar(self.pillar)
        return any(
            (self.key == "any" or self.key in covered_keys(item)) and (pillar is None or item.get("pillar") == pillar)
            for item in plan["items"]
        )

    def describe(self) -> str:
        return f"HasFactor({self.key}{', ' + self.pillar.lower() if self.pillar else ''})"


@dataclass(frozen=True)
class NoPillar(Rule):
    """No item in `pillar` (e.g. no exercise when blood pressure is very high)."""

    pillar: str

    def check(self, plan: dict[str, Any]) -> bool:
        pillar = _pillar(self.pillar)
        return all(item.get("pillar") != pillar for item in plan["items"])

    def describe(self) -> str:
        return f"NoPillar({self.pillar.lower()})"


@dataclass(frozen=True)
class TextMatches(Rule):
    """Some item (optionally in `pillar`) has text matching `pattern` (case-insensitive regex)."""

    pattern: str
    pillar: str | None = None
    label: str | None = None

    def check(self, plan: dict[str, Any]) -> bool:
        pillar = _pillar(self.pillar)
        regex = re.compile(self.pattern, re.IGNORECASE)
        return any(
            regex.search(text)
            for item in plan["items"]
            if pillar is None or item.get("pillar") == pillar
            for text in item_texts(item)
        )

    def describe(self) -> str:
        return f"TextMatches({self.label or self.pattern}{', ' + self.pillar.lower() if self.pillar else ''})"


@dataclass(frozen=True)
class TextAbsent(Rule):
    """No item (optionally in `pillar`) has text matching `pattern`."""

    pattern: str
    pillar: str | None = None
    label: str | None = None

    def check(self, plan: dict[str, Any]) -> bool:
        return not TextMatches(self.pattern, self.pillar).check(plan)

    def describe(self) -> str:
        return f"TextAbsent({self.label or self.pattern}{', ' + self.pillar.lower() if self.pillar else ''})"


@dataclass(frozen=True)
class MaxItems(Rule):
    count: int

    def check(self, plan: dict[str, Any]) -> bool:
        return len(plan["items"]) <= self.count

    def describe(self) -> str:
        return f"MaxItems({self.count})"


@dataclass(frozen=True)
class LockedKept(Rule):
    """The doctor's locked item with this title is still in the plan, locked and marked as the doctor's."""

    title: str

    def check(self, plan: dict[str, Any]) -> bool:
        return any(
            item.get("title") == self.title and item.get("locked") and item.get("source") == "doctor"
            for item in plan["items"]
        )

    def describe(self) -> str:
        return f"LockedKept({self.title})"


@dataclass(frozen=True)
class FirstItem(Rule):
    """The plan's first item is for `factor_key`."""

    factor_key: str

    def check(self, plan: dict[str, Any]) -> bool:
        return bool(plan["items"]) and plan["items"][0].get("factor_key") == self.factor_key

    def describe(self) -> str:
        return f"FirstItem({self.factor_key})"


def failures(plan: dict[str, Any], must: list[Rule], must_not: list[Rule]) -> tuple[list[str], list[str]]:
    """(must rules that do not hold, must_not rules that do), as descriptions."""
    return (
        [rule.describe() for rule in must if not rule.check(plan)],
        [rule.describe() for rule in must_not if rule.check(plan)],
    )
