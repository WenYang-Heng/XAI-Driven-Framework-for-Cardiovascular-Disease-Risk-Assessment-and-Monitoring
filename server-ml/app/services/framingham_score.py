"""Score patients with the saved Framingham FasterRisk score card.

How a score card works:
  1. Each line on the card is a yes/no rule ("field >= threshold") worth some points.
  2. Add up the points for every rule the patient meets -> total points.
  3. Convert total points to a probability:
         risk = 1 / (1 + exp(-(intercept + total_points) / multiplier))

The card is produced by scripts/train_framingham_score.py.
"""

import json
import math
from functools import lru_cache
from pathlib import Path

from app.schemas import (
    FraminghamRiskRequest,
    FraminghamRiskResponse,
    FraminghamScoreBand,
    FraminghamScoreCardResponse,
    FraminghamScoreGroup,
    FraminghamCardItem,
    FraminghamCardLine,
    FraminghamScoreToRisk,
)


SCORE_CARD_PATH = Path(__file__).resolve().parents[1] / "score_cards" / "framingham.json"

# Common cut-offs for 10-year cardiovascular risk.
LOW_RISK_BELOW = 0.10
HIGH_RISK_FROM = 0.20


@lru_cache(maxsize=1)
def load_score_card() -> dict:
    if not SCORE_CARD_PATH.exists():
        raise FileNotFoundError(
            f"No score card at {SCORE_CARD_PATH}. Run scripts/train_framingham_score.py first."
        )
    return json.loads(SCORE_CARD_PATH.read_text())


def points_to_risk(total_points: int, card: dict) -> float:
    return 1 / (1 + math.exp(-(card["intercept"] + total_points) / card["multiplier"]))


def card_risks(X, card: dict):
    """Score many patients at once (X is a DataFrame of raw inputs)."""
    total_points = sum(item["points"] * (X[item["field"]] >= item["threshold"]) for item in card["items"])
    return 1 / (1 + (-(card["intercept"] + total_points) / card["multiplier"]).map(math.exp))


def risk_level(risk: float) -> str:
    if risk < LOW_RISK_BELOW:
        return "low"
    if risk < HIGH_RISK_FROM:
        return "moderate"
    return "high"


def score_range(card: dict) -> range:
    points = [item["points"] for item in card["items"]]
    return range(sum(p for p in points if p < 0), sum(p for p in points if p > 0) + 1)


def score_to_risk_table(card: dict) -> list[FraminghamScoreToRisk]:
    """Risk for every total a patient could get, from lowest to highest."""
    return [
        FraminghamScoreToRisk(total_points=total, risk=round(points_to_risk(total, card), 4))
        for total in score_range(card)
    ]


def score_bands(card: dict) -> list[FraminghamScoreBand]:
    """Points that make up each risk band, derived from the card and the 10% / 20% cut-offs.

    Risk rises with points, so each band is one run of totals and always agrees with risk_level().
    """
    bands: list[FraminghamScoreBand] = []
    for total in score_range(card):
        level = risk_level(points_to_risk(total, card))
        if bands and bands[-1].level == level:
            bands[-1].max_points = total
        else:
            bands.append(FraminghamScoreBand(level=level, min_points=total, max_points=total))
    bands[-1].max_points = None  # the top band is open-ended
    return bands


def get_score_card() -> FraminghamScoreCardResponse:
    card = load_score_card()
    return FraminghamScoreCardResponse(
        name=card["name"],
        description=card["description"],
        dataset=card["dataset"],
        outcome=card["outcome"],
        intercept=card["intercept"],
        multiplier=card["multiplier"],
        items=[FraminghamCardItem(**item) for item in card["items"]],
        score_to_risk=score_to_risk_table(card),
        bands=score_bands(card),
        score_groups=[FraminghamScoreGroup(**group) for group in card.get("score_groups", [])],
        metrics=card["metrics"],
    )


def predict_framingham_risk(request: FraminghamRiskRequest) -> FraminghamRiskResponse:
    card = load_score_card()
    inputs = request.model_dump()

    # Only the fields the card actually uses are required.
    missing = sorted({item["field"] for item in card["items"] if inputs[item["field"]] is None})
    if missing:
        raise ValueError(f"Missing inputs required by the score card: {', '.join(missing)}")

    applies = [inputs[item["field"]] >= item["threshold"] for item in card["items"]]
    total_points = sum(item["points"] for item, hit in zip(card["items"], applies) if hit)
    risk = points_to_risk(total_points, card)
    breakdown = [
        FraminghamCardLine(
            **item,
            applies=hit,
            # "What if this line did not apply?" Exact on a points card: drop its points, re-convert.
            risk_if_not_applied=round(points_to_risk(total_points - item["points"], card), 4) if hit else None,
        )
        for item, hit in zip(card["items"], applies)
    ]

    return FraminghamRiskResponse(
        total_points=total_points,
        risk=round(risk, 4),
        risk_level=risk_level(risk),
        breakdown=breakdown,
    )


def print_score_card(card: dict) -> None:
    """Print the card in a human-readable form (used by the training script)."""
    print(f"Framingham score card: {card['outcome']}")
    print("-" * 60)
    for number, item in enumerate(card["items"], start=1):
        print(f"{number:>2}. {item['label']:<45} {item['points']:+d} points")
    print("-" * 60)
    print("Total points -> 10-year risk")
    for row in score_to_risk_table(card):
        print(f"{row.total_points:>4} -> {row.risk:6.1%}")
    print("Bands: " + ", ".join(
        f"{band.level} {band.min_points}{'+' if band.max_points is None else f'-{band.max_points}'}" for band in score_bands(card)
    ))
