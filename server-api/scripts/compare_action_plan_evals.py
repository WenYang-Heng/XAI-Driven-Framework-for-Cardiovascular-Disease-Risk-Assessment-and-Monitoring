"""Compare two runs of scripts.eval_action_plans, case by case (reads their JSON files; no AI, no database).

    .venv/Scripts/python -m scripts.compare_action_plan_evals baseline.json candidate.json

Refuses runs that are not comparable: another split, other cases, or other scoring, rules or evidence. Shows raw
totals with rates, and wins / losses / ties per case, because one case can hide another in an average. It does not
decide a rollout: a small difference on this many synthetic cases is not evidence of a real one.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SAME_VERSIONS = ("cases", "scoring", "rules", "evidence")
# (row field, True when higher is better)
CASE_MEASURES = (
    ("built", True), ("ai_items_saved", True), ("first_rules_failed", False), ("regen_rules_failed", False), ("first_usefulness_pass_rate", True),
    ("regen_usefulness_pass_rate", True), ("first_drivers_supported", True), ("steps_accepted", True), ("steps_fallback", False),
    ("judge_specificity", True), ("judge_accuracy", True), ("judge_variety", True), ("first_cost_rm", False), ("regen_cost_rm", False),
)
SUMMARY_MEASURES = (
    "cases_all_rules_met", "cases_scheduled", "limit_violations", "number_violations", "goal_preservation_rate",
    "supported_driver_coverage", "ai_items_passing_all_rate", "ai_share_of_writable", "ai_delivery_rate", "ai_repair_rate", "first_plans_writer_failed",
    "duplicate_rate", "items_over_length", "accepted_step_rate", "unchanged_step_rate", "step_fallback_rate", "plans_with_a_new_step",
    "cost_rm_per_accepted_step", "generation_cost_rm_per_plan", "failed_case_cost_rm", "spent_rm_this_run",
    "judged_pairs", "judge_specificity", "judge_accuracy", "judge_variety",
)


def scheduled(run: dict[str, Any]) -> list[str]:
    """Every case of a run, finished or failed."""
    return [*(row["case"] for row in run["rows"]), *run["summary"]["failed_builds"]]


def problems(first: dict[str, Any], second: dict[str, Any]) -> list[str]:
    """Why the two runs can't be compared (empty when they can)."""
    found = [f"different {key}" for key in SAME_VERSIONS if first["versions"][key] != second["versions"][key]]
    old, new = first["run"]["basis"], second["run"]["basis"]
    found += [f"different {key.replace('_', ' ')}" for key in sorted({*old, *new}) if old.get(key) != new.get(key)]
    returned = [run["run"].get("returned_models") or [] for run in (first, second)]
    if all(returned) and returned[0] != returned[1]:
        found.append("the provider reported different models")
    if first["run"]["split"] != second["run"]["split"]:
        found.append("different split")
    if first["run"]["ai_text"] != second["run"]["ai_text"] and "templates only" in (first["run"]["ai_text"], second["run"]["ai_text"]):
        found.append("one run has AI text and the other only templates")
    for run in (first, second):
        if not run["run"]["complete"]:
            found.append(f"incomplete run ({run['run']['generator']})")
    names = [scheduled(run) for run in (first, second)]
    if any(len(set(each)) != len(each) for each in names):
        found.append("a case name appears twice")
    if set(names[0]) != set(names[1]):
        found.append("different case names")
    return found


def paired(first: dict[str, Any], second: dict[str, Any]) -> dict[str, dict[str, int]]:
    """Per measure: cases where the second run is better, worse or the same, over every scheduled case. A failed case
    loses on "built"; its other measures are not measured, like any other missing value."""
    before, after = ({row["case"]: {**row, "built": 1} for row in run["rows"]} for run in (first, second))
    names = sorted({*scheduled(first), *scheduled(second)})
    result = {}
    for key, higher in CASE_MEASURES:
        counts = {"wins": 0, "losses": 0, "ties": 0, "not_measured": 0}
        for name in names:
            missing = {"built": 0}
            old, new = before.get(name, missing).get(key), after.get(name, missing).get(key)
            if old is None or new is None:
                counts["not_measured"] += 1
            elif old == new:
                counts["ties"] += 1
            else:
                counts["wins" if (new > old) == higher else "losses"] += 1
        result[key] = counts
    return result


def cost_gate(first: dict[str, Any], second: dict[str, Any]) -> str:
    old, new = (run["summary"].get("generation_cost_rm_per_plan") for run in (first, second))
    if not old or new is None:
        return "not measured"  # a free baseline (templates, or unpriced) says nothing about cost
    return "pass" if new <= old else "fail"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args(argv)
    first, second = (json.loads(path.read_text(encoding="utf-8")) for path in (args.baseline, args.candidate))
    found = problems(first, second)
    if found:
        print("Not comparable: " + "; ".join(found))
        return 2
    for label, run in (("Baseline", first), ("Candidate", second)):
        print(f"{label}: {run['run']['generator']}, V2 {'on' if run['run']['v2'] else 'off'}, {run['run']['ai_text']}, split {run['run']['split']}")
    print(f"\n{'Measure':34}{'baseline':>16}{'candidate':>16}")
    for key in SUMMARY_MEASURES:
        print(f"{key:34}{str(first['summary'].get(key)):>16}{str(second['summary'].get(key)):>16}")
    print(f"\n{'Per case (candidate vs baseline)':34}{'wins':>8}{'losses':>8}{'ties':>8}{'n/a':>8}")
    for key, counts in paired(first, second).items():
        print(f"{key:34}" + "".join(f"{value:>8}" for value in counts.values()))
    print("\nCandidate targets")
    for key, value in {**second["gates"], "cost_vs_baseline": cost_gate(first, second)}.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
