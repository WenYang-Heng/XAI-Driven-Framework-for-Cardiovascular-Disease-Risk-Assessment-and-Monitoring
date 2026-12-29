"""Which model scores patient check-ins: the clinicians' Tehran model, or the FasterRisk score card used before it."""

import os

from app.features import TEHRAN_MODEL

SCORE_CARD = "fasterrisk_score_card"


def in_use() -> str:
    """Off until the simulator, the chat and the action plan understand the Tehran model too."""
    return TEHRAN_MODEL if os.getenv("PATIENT_RISK_MODEL") == TEHRAN_MODEL else SCORE_CARD


def uses_tehran() -> bool:
    return in_use() == TEHRAN_MODEL
