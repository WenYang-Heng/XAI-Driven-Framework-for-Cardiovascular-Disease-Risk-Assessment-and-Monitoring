"""Which guideline citations a vetted template may show (ACTION_PLAN_V2_ENABLED).

Design: docs/action-plan-generator-architecture.md §5. The mapping (config/action_plan_evidence.yaml) ties each
citation to one approved claim: its source, printed page, section, the exact chunk in the local index (with a
content digest), a status and the template slots it may be cited on. A template keeps a citation only when its
claim is accepted (status pdf or index), approved for that slot and, where set, applies to the patient's reading.
Anything else is dropped: an unverified claim or a citation on the wrong card is not shown.

A valid citation shows where a claim comes from; it does not prove every sentence on the card (§5).
"""

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

EVIDENCE_PATH = Path(__file__).resolve().parent.parent / "config" / "action_plan_evidence.yaml"
ACCEPTED = frozenset({"pdf", "index"})


@lru_cache(maxsize=1)
def evidence() -> dict[str, Any]:
    with EVIDENCE_PATH.open(encoding="utf-8") as file:
        return yaml.safe_load(file)


def _key(source: dict[str, Any]) -> tuple[str, int, str]:
    return (str(source.get("source_name") or ""), int(source.get("page") or 0), str(source.get("section") or ""))


@lru_cache(maxsize=1)
def _by_citation() -> dict[tuple[str, int, str], tuple[str, dict[str, Any]]]:
    return {_key(claim): (claim_id, claim) for claim_id, claim in evidence()["claims"].items()}


def claim_for(source: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """(claim id, entry) for a template citation, or None when the mapping has no entry for it."""
    return _by_citation().get(_key(source))


def _applies(condition: str | None, assessment_input: dict[str, Any]) -> bool:
    if condition is None:
        return True
    if condition == "bp_at_or_above_140_90":
        from app.services.action_plan_factors import _number

        systolic = _number(assessment_input.get("systolic_bp"))
        diastolic = _number(assessment_input.get("diastolic_bp"))
        return (systolic is not None and systolic >= 140) or (diastolic is not None and diastolic >= 90)
    raise ValueError(f"unknown applies_when condition: {condition}")


def accepted_sources(sources: list[dict[str, Any]], template_key: str, assessment_input: dict[str, Any]) -> list[dict[str, Any]]:
    """The citations a template slot (`factor:pillar`) may show for this patient, in their original order."""
    kept = []
    for source in sources or []:
        found = claim_for(source)
        if found is None:
            continue
        _, claim = found
        if claim["status"] in ACCEPTED and template_key in claim["templates"] and _applies(claim.get("applies_when"), assessment_input):
            kept.append(source)
    return kept


def claim_ids(sources: list[dict[str, Any]]) -> list[str]:
    """The claim ids behind a card's citations (for the plan's audit metadata)."""
    return [found[0] for source in sources or [] if (found := claim_for(source))]
