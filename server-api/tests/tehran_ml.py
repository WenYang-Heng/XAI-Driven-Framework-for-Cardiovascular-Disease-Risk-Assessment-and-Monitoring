"""server-ml's Tehran answers for tests: the saved network itself, without server-ml's libraries (server-ml/app/services/tehran_model.py)."""

import json
import math
from pathlib import Path

SAVED = json.loads((Path(__file__).resolve().parents[2] / "server-ml/app/resources/tehran_network.json").read_text(encoding="utf-8"))
VERSION = "tehran-cvd10-tehran_network"


def risk(inputs: dict) -> float:
    values = {**inputs, "earlier_disease": max(inputs["prevalent_stroke"], inputs["prevalent_chd"])}
    x = [(values[name] - center) / spread for name, center, spread in zip(SAVED["inputs"], SAVED["center"], SAVED["spread"])]
    n, h = len(x), SAVED["hidden"]
    total = 0.0
    for w in SAVED["members"]:
        layer = [math.tanh(sum(x[i] * w[n + 1 + i * h + k] for i in range(n)) + w[-2 * h + k]) for k in range(h)]
        odds = sum(x[i] * w[i] for i in range(n)) + w[n] + sum(layer[k] * w[-h + k] for k in range(h))
        total += 1 / (1 + math.exp(-odds))
    return round(total / len(SAVED["members"]), 4)


def level(score: float) -> str:
    return "high" if score >= 0.2 else "moderate" if score >= 0.1 else "low"


def answer(inputs: dict) -> dict:
    score = risk(inputs)
    return {"risk_score": score, "risk_level": level(score), "model_version": VERSION}
