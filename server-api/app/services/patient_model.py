"""Which model scores patient check-ins: the clinicians' Tehran model, or the FasterRisk score card used before it."""

import os

from app.features import TEHRAN_MODEL

SCORE_CARD = "fasterrisk_score_card"


def in_use() -> str:
    """The Tehran model since 30 December 2026. PATIENT_RISK_MODEL=fasterrisk_score_card goes back to the score card, for a rollback:
    saved check-ins of both kinds can always be read."""
    return SCORE_CARD if os.getenv("PATIENT_RISK_MODEL") == SCORE_CARD else TEHRAN_MODEL


def uses_tehran() -> bool:
    return in_use() == TEHRAN_MODEL
