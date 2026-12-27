"""Cholesterol and blood sugar in mmol/L, the unit Malaysian labs report.

Everyone reads and types mmol/L. Saved values, the API and the models stay in mg/dL, the unit the models were trained
on, so changing the unit on screen changes no risk result. This is the only place in server-api that converts between
the two (the frontend's copy is frontend/src/lib/labUnits.ts).
"""

import re
from typing import Any

CHOLESTEROL_MG_PER_MMOL = 38.67
GLUCOSE_MG_PER_MMOL = 18.016


def cholesterol_mmol(mgdl: float) -> float:
    return round(float(mgdl) / CHOLESTEROL_MG_PER_MMOL, 1)


def cholesterol_text(mgdl: float) -> str:
    """240 -> "6.2 mmol/L"."""
    return f"{cholesterol_mmol(mgdl):.1f} mmol/L"


def glucose_text(mgdl: float) -> str:
    return f"{float(mgdl) / GLUCOSE_MG_PER_MMOL:.1f} mmol/L"


_MGDL = re.compile(r"(\d+(?:\.\d+)?)(?:(\s*(?:to|-|–)\s*)(\d+(?:\.\d+)?))?\s*mg/dl", re.IGNORECASE)
_TESTS = re.compile(r"(cholesterol)|(glucose|blood sugar)", re.IGNORECASE)


def in_mmol(value: Any) -> Any:
    """Text saved while the app still used mg/dL, rewritten for display (also inside lists and dicts). An amount is left
    alone when nothing says which of the two tests it is, because they convert differently."""
    if isinstance(value, dict):
        return {key: in_mmol(item) for key, item in value.items()}
    if isinstance(value, list):
        return [in_mmol(item) for item in value]
    if not isinstance(value, str) or "mg/d" not in value.lower():
        return value

    def rewritten(amount: re.Match[str]) -> str:
        tests = [*_TESTS.finditer(value, 0, amount.start())][-1:] or [*_TESTS.finditer(value, amount.end())][:1]
        if not tests:
            return amount[0]
        factor = CHOLESTEROL_MG_PER_MMOL if tests[0][1] else GLUCOSE_MG_PER_MMOL
        low, between, high = amount.groups()
        shown = f"{float(low) / factor:.1f}"
        return f"{shown}{between}{float(high) / factor:.1f} mmol/L" if high else f"{shown} mmol/L"

    return _MGDL.sub(rewritten, value)
