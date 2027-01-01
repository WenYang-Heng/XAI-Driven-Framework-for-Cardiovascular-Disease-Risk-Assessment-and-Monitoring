"""Evaluate the chatbot what-if parser and reply hygiene on fictional phrasings (offline, $0).

For each phrasing (none taken from the unit tests) the parser's result is compared with the expected outcome:
- exact match: the same levers and values, the same clarification, None for questions that are not what-ifs,
  the same unscored habits (target >= 95%);
- wrong numbers: a scored lever whose value differs from the expected one, or a scored lever where none was
  expected (target 0): these are the errors that would show a patient a wrong estimate;
- clarification rate: share of phrasings answered with a question instead of a number.

Each scored phrasing is then run through the scenario builder and the simulator, with server-ml replaced by the
saved 8-rule card (server-ml/app/score_cards/framingham.json), and the template reply is checked by the reply
guard: no relative percentages and no number that is not on the card. `--replies FILE` (JSON lines with
"reply" and "card") checks recorded AI replies the same way.

Usage (from server-api/):
    .venv/Scripts/python -m scripts.eval_what_if
    .venv/Scripts/python -m scripts.eval_what_if --replies replies.jsonl
"""

import argparse
import asyncio
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.models import PatientAssessmentRequest, PatientSimulationRequest  # noqa: E402
from app.services import chatbot_fallback_service, ml_client, simulation_safety, simulator  # noqa: E402
from app.services.chatbot_what_if import parse, to_scenario  # noqa: E402
from app.services.chatbot_what_if_view import build_card  # noqa: E402

CARD_FILE = ROOT.parent / "server-ml" / "app" / "score_cards" / "framingham.json"
FICTIONAL_PATIENT = {
    "user_id": "00000000-0000-0000-0000-0000000e7a11", "age": 58, "sex": "female", "height_cm": 158, "weight": 70,
    "bp_input_type": "exact", "systolic_bp": 158, "diastolic_bp": 102, "cholesterol_input_type": "exact", "total_cholesterol": 236,
    "glucose_category": "well_above_normal", "diabetes_history": "no", "smoking_status": "yes", "cigarettes_per_day": "10_or_more",
    "diagnosed_hypertension": "yes", "activity_level": "low", "alcohol_intake": "no",
}

# (phrasing, expected) — expected is None (not a what-if), or a dict with any of:
#   levers: {...}, clarify: "lever:reason", unscored: [...], impossible: [...], best: True
CASES: list[tuple[str, dict[str, Any] | None]] = [
    # scored levers
    ("what if i stopped smoking", {"levers": {"smoking": {"action": "quit"}}}),
    ("Suppose I give up smoking for good, what happens to my risk?", {"levers": {"smoking": {"action": "quit"}}}),
    ("What if I'm smoke-free next year?", {"levers": {"smoking": {"action": "quit"}}}),
    ("What if I drop 4 kg?", {"levers": {"weight": {"delta_kg": -4.0}}}),
    ("what if i lost 8 kilos", {"levers": {"weight": {"delta_kg": -8.0}}}),
    ("What if I shed 10% of my body weight?", {"levers": {"weight": {"delta_pct": -10.0}}}),
    ("What if I weighed 62 kg?", {"levers": {"weight": {"kg": 62.0}}}),
    ("What if my BMI was 24?", {"levers": {"weight": {"bmi": 24.0}}}),
    ("What if my BMI goes under 23?", {"levers": {"weight": {"bmi": 22.9}}}),
    ("What if my BP is 135/85?", {"levers": {"blood_pressure": {"systolic": 135.0, "diastolic": 85.0}}}),
    ("What if my blood pressure were 128 over 80?", {"levers": {"blood_pressure": {"systolic": 128.0, "diastolic": 80.0}}}),
    ("What if my lower number is 92?", {"levers": {"blood_pressure": {"diastolic": 92.0}}}),
    ("What if my systolic drops to 138?", {"levers": {"blood_pressure": {"systolic": 138.0}}}),
    ("What if I get my blood pressure to target?", {"levers": {"blood_pressure": {"target": True}}}),
    ("What if my total cholesterol is 185?", {"levers": {"cholesterol": {"mgdl": 185.0}}}),
    ("What if my cholesterol comes down to 4.9 mmol/L?", {"levers": {"cholesterol": {"mgdl": 189.0}}}),
    ("What if my cholesterol was under 200 mg/dL?", {"levers": {"cholesterol": {"mgdl": 199.0}}}),
    ("What if my cholesterol is healthy?", {"levers": {"cholesterol": {"category": "normal"}}}),
    ("What if my blood sugar was 5.6?", {"levers": {"glucose": {"category": "above_normal"}}}),
    ("What if my glucose is under control?", {"levers": {"glucose": {"category": "normal"}}}),
    ("If I quit smoking and lose 6 kg, what is my risk?", {"levers": {"smoking": {"action": "quit"}, "weight": {"delta_kg": -6.0}}}),
    (
        "What if I stop smoking, my BP is 130/80 and my cholesterol is 190?",
        {"levers": {"smoking": {"action": "quit"}, "blood_pressure": {"systolic": 130.0, "diastolic": 80.0}, "cholesterol": {"mgdl": 190.0}}},
    ),
    ("What if I lose 5 kg and walk every day?", {"levers": {"weight": {"delta_kg": -5.0}}, "unscored": ["activity"]}),
    ("What if I quit smoking and cut down on salt?", {"levers": {"smoking": {"action": "quit"}}, "unscored": ["salt"]}),
    ("What's the best I can reach?", {"best": True}),
    ("What if I do everything right?", {"best": True}),
    # unscored habits only
    ("What if I exercise 150 minutes a week?", {"unscored": ["activity"]}),
    ("What if I sleep better and manage stress?", {"unscored": ["sleep", "stress"]}),
    ("What if I stop drinking alcohol?", {"unscored": ["alcohol"]}),
    ("What if I eat more vegetables and less fried food?", {"unscored": ["diet"]}),
    # clarifications
    ("What if I cut back to 3 cigarettes a day?", {"clarify": "smoking:cut_down"}),
    ("What if I smoke half as much?", {"clarify": "smoking:cut_down"}),
    ("What if I lose a bit of weight?", {"clarify": "weight:vague"}),
    ("What if my blood pressure is 125?", {"clarify": "blood_pressure:ambiguous_number"}),
    ("What if I improve my cholesterol?", {"clarify": "cholesterol:vague"}),
    ("What if I lose 3 kg a month?", {"clarify": "weight:vague"}),
    # impossible
    ("What if I take up smoking again?", {"impossible": ["start_smoking"]}),
    ("What if I was 35 again?", {"impossible": ["age"]}),
    # not what-ifs
    ("Why is my risk high?", None),
    ("My doctor said to quit smoking. How do I start?", None),
    ("What is a normal cholesterol level?", None),
    ("Is 130/85 good?", None),
    ("How can I lose weight safely?", None),
    ("What does stage 2 blood pressure mean?", None),
    ("Should I exercise if my blood pressure is high?", None),
    # added after the first run (fresh phrasings, not the ones fixed)
    ("What if my weight comes down to 65 kg?", {"levers": {"weight": {"kg": 65.0}}}),
    ("Imagine my diastolic was 88", {"levers": {"blood_pressure": {"diastolic": 88.0}}}),
    ("What if I quit cigarettes and my glucose is normal?", {"levers": {"smoking": {"action": "quit"}, "glucose": {"category": "normal"}}}),
    ("What if I only smoke 2 sticks?", {"clarify": "smoking:cut_down"}),
    ("Do I need medicine if my cholesterol is 240?", None),
]

# ---------------- reply guard ----------------

RELATIVE = re.compile(
    r"\b\d+(?:\.\d+)?\s*%\s*(?:lower|less|higher|more|reduction|decrease|increase|drop|cut)\b"
    r"|\b(?:reduce[sd]?|lower[sd]?|cut[s]?|drop[s]?|increase[sd]?)\s+(?:your\s+)?(?:risk\s+)?by\s+\d+(?:\.\d+)?\s*%"
    r"|\bhalve[sd]?\b|\bhalf\s+(?:your|the)\s+risk\b|\bdouble[sd]?\s+(?:your|the)\s+risk\b|\b\d+\s*times\s+(?:lower|higher|less|more)\b",
    re.IGNORECASE,
)
PERCENT = re.compile(r"<?\d+(?:\.\d+)?\s*%")
POINTS = re.compile(r"\b(\d+)\s+percentage\s+points?\b", re.IGNORECASE)
OUT_OF_100 = re.compile(r"\b(\d+)\s+out of 100\b", re.IGNORECASE)
ALLOWED_PERCENTS = {"34%", "24%", "10%", "20%"}  # calibration caveat and band cut-offs


def guard_reply(reply: str, card: dict[str, Any] | None) -> list[str]:
    """Problems in a reply: relative percentages, or a %/points/frequency number not on the card."""
    # The app states its own change as "12% lower": the difference between the two percentages shown, not a relative one.
    for text in [card["change_text"], *(c["change_text"] for c in card.get("changes", []))] if card else []:
        reply = re.sub(rf"(?<![\d.]){re.escape(text)}(?! risk)", "", reply, flags=re.IGNORECASE)
    problems = [f"relative: {match.group(0)!r}" for match in RELATIVE.finditer(reply)]
    labels = set(ALLOWED_PERCENTS)
    points: set[str] = set()
    people: set[str] = set()
    if card:
        labels |= {card["baseline_label"], card["scenario_label"], card["best_label"]}
        points |= {m.group(1) for text in [card["change_text"], *(c["change_text"] for c in card.get("changes", []))] for m in POINTS.finditer(text)}
        people |= {m.group(1) for m in OUT_OF_100.finditer(card["natural_frequency"])}
    for match in PERCENT.finditer(reply):
        if match.group(0).replace(" ", "") not in labels:
            problems.append(f"ungrounded percent: {match.group(0)!r}")
    for match in POINTS.finditer(reply):
        if match.group(1) not in points:
            problems.append(f"ungrounded points: {match.group(0)!r}")
    for match in OUT_OF_100.finditer(reply):
        if match.group(1) not in people:
            problems.append(f"ungrounded frequency: {match.group(0)!r}")
    return problems


# ---------------- scoring offline ----------------


def offline_score_card():
    card = json.loads(CARD_FILE.read_text(encoding="utf-8"))

    def risk(points: int) -> float:
        return round(1 / (1 + math.exp(-(card["intercept"] + points) / card["multiplier"])), 4)

    def level(value: float) -> str:
        return "high" if value >= 0.20 else "moderate" if value >= 0.10 else "low"

    async def score(scenarios: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        results = {}
        for name, inputs in scenarios.items():
            hits = [(line, float(inputs[line["field"]]) >= line["threshold"]) for line in card["items"]]
            total = sum(line["points"] for line, hit in hits if hit)
            results[name] = {
                "name": name, "total_points": total, "risk": risk(total), "risk_level": level(risk(total)),
                "breakdown": [{**line, "applies": hit, "risk_if_not_applied": risk(total - line["points"]) if hit else None} for line, hit in hits],
            }
        return results

    ml_client.score_card_scenarios = score  # type: ignore[assignment]


def outcome(parsed) -> dict[str, Any] | None:
    if parsed is None:
        return None
    result: dict[str, Any] = {}
    if parsed.levers:
        result["levers"] = parsed.levers
    if parsed.clarify:
        result["clarify"] = f"{parsed.clarify[0].lever}:{parsed.clarify[0].reason}"
    if parsed.unscored:
        result["unscored"] = sorted(parsed.unscored)
    if parsed.impossible:
        result["impossible"] = sorted(parsed.impossible)
    if parsed.best_achievable:
        result["best"] = True
    return result


def wrong_numbers(expected: dict[str, Any] | None, got: dict[str, Any] | None) -> list[str]:
    """Scored levers that would put a wrong number on the card."""
    expected_levers = (expected or {}).get("levers", {})
    got_levers = (got or {}).get("levers", {})
    return [
        f"{lever}: expected {expected_levers.get(lever)} got {spec}"
        for lever, spec in got_levers.items()
        if expected_levers.get(lever) != spec
    ]


async def card_and_reply(parsed) -> tuple[dict[str, Any] | None, str]:
    baseline = PatientAssessmentRequest(**FICTIONAL_PATIENT)
    best_only = parsed.best_achievable
    build = to_scenario({} if best_only else parsed.levers, baseline)
    if build.scenario is None and not best_only:
        return None, ""
    scenario = baseline if best_only else build.scenario
    result = await simulator.simulate(PatientSimulationRequest(baseline=baseline, scenario=scenario))
    warnings = simulation_safety.assess_scenario(baseline, scenario, result)
    card = build_card(result, warnings, parsed.levers, "eval", build.notes, best_only).model_dump()
    turn = {"status": "card", "unscored": parsed.unscored, "salt_substitute": parsed.salt_substitute, "notes": build.notes}
    return card, chatbot_fallback_service.what_if_reply(turn, card)


async def main() -> None:
    args = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    args.add_argument("--replies", help="JSON lines with 'reply' and 'card' to check with the reply guard")
    options = args.parse_args()
    offline_score_card()

    rows, wrong, clarified, guard_problems, cards = [], [], 0, [], 0
    for message, expected in CASES:
        parsed = parse(message)
        got = outcome(parsed)
        exact = got == expected
        wrong += [f"{message!r}: {item}" for item in wrong_numbers(expected, got)]
        clarified += bool(got and "clarify" in got)
        rows.append((exact, message, expected, got))
        if parsed is not None and parsed.needs_score:
            card, reply = await card_and_reply(parsed)
            if card:
                cards += 1
                guard_problems += [f"{message!r}: {problem}" for problem in guard_reply(reply, card)]

    if options.replies:
        for line in Path(options.replies).read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                guard_problems += [f"recorded: {problem}" for problem in guard_reply(record["reply"], record.get("card"))]

    exact_count = sum(row[0] for row in rows)
    for exact, message, expected, got in rows:
        if not exact:
            print(f"MISMATCH {message!r}\n  expected {expected}\n  got      {got}")
    print("\nSummary")
    print(f"  phrasings: {len(rows)} (lever {sum(1 for _, e in CASES if e and 'levers' in e)}, "
          f"not a what-if {sum(1 for _, e in CASES if e is None)})")
    print(f"  exact match: {exact_count}/{len(rows)} = {exact_count / len(rows):.1%} (target >= 95%)")
    print(f"  wrong numbers: {len(wrong)} (target 0)")
    for item in wrong:
        print(f"    {item}")
    print(f"  clarification rate: {clarified}/{len(rows)} = {clarified / len(rows):.1%}")
    print(f"  cards scored offline: {cards}; reply guard problems: {len(guard_problems)} (target 0)")
    for item in guard_problems:
        print(f"    {item}")
    if exact_count / len(rows) < 0.95 or wrong or guard_problems:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
