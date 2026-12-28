"""Everyone aged 45 and over in NHEFS with no earlier heart disease, beside the Framingham calculator, at the 20% line.

    .venv/bin/python scripts/nhefs_everyone.py --folder data/raw/nhefs

Outcome: a first heart attack, angina or other coronary disease, stroke, TIA, heart failure or leg artery disease within
10 years, close to what the calculator predicts. Everyone's risk comes from models that never saw them, 50 times over.

To state with it: NHEFS has no blood glucose, only a urine strip test. Ages 45+ and this outcome were picked in earlier
rounds on part of these people (scripts/nhefs_experiment.py), so this is not a fresh check. The calculator is the BMI
version, because NHEFS has no HDL, and is used as published, while the models learned from the same study.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.services.framingham_reference import general_cvd_risk
from scripts import nhefs_experiment as nhefs
from scripts.charls_experiment import score_at_cutoff
from scripts.market_calculator import sensitivity_at
from scripts.nhanes1999_experiment import corrected

YEARS, MINIMUM_AGE, CALCULATOR_MAXIMUM_AGE = 10, 45, 74
MODELS = ["random_forest", "neural_network"]
REPEATS = 50
DRAWS = 1000
SCORES = ("auc", "sensitivity", "specificity")
INPUT_SETS = {
    "app inputs without glucose": nhefs.INPUTS,
    "app inputs + urine glucose": [*nhefs.INPUTS, "urine_glucose"],
    "app inputs + urine glucose + habits and symptoms": [*nhefs.INPUTS, *nhefs.HABITS, *nhefs.SYMPTOMS, "urine_glucose"],
}


def differences(outcomes: np.ndarray, ours: np.ndarray, theirs: np.ndarray) -> pd.DataFrame:
    """Model minus calculator, with 95% intervals from resampling people."""
    rng = np.random.default_rng(42)

    def gap(rows: np.ndarray) -> list[float]:
        mine, other = (score_at_cutoff(outcomes[rows], risks[rows]) for risks in (ours, theirs))
        level = other["specificity"]
        found = sensitivity_at(outcomes[rows], ours[rows], level) - sensitivity_at(outcomes[rows], theirs[rows], level)
        return [*(mine[key] - other[key] for key in SCORES), found]

    draws = [gap(rng.integers(0, len(outcomes), len(outcomes))) for _ in range(DRAWS)]
    low, high = np.percentile(draws, [2.5, 97.5], axis=0)
    return pd.DataFrame({"difference": gap(np.arange(len(outcomes))), "low": low, "high": high}, index=[*SCORES, "found at the same specificity"])


def _average(outcomes: np.ndarray, runs: list[np.ndarray]) -> dict:
    scores = pd.DataFrame([score_at_cutoff(outcomes, run) for run in runs])
    return {**scores[[*SCORES, "mean_risk", "observed"]].mean(), f"met all, of {REPEATS}": scores["meets_target"].sum()}


def report(people: pd.DataFrame) -> None:
    outcomes = people["cvd"].to_numpy()
    print(f"{len(people):,} people aged {MINIMUM_AGE}+ with no earlier heart disease, {int(outcomes.sum())} with a first event in {YEARS} years")
    made_for = (people["age"] <= CALCULATOR_MAXIMUM_AGE).to_numpy()
    calculator = general_cvd_risk(people)[made_for]
    rows, beside = {}, {("Framingham calculator (BMI)", ""): _average(outcomes[made_for], [calculator])}
    gaps = {}
    for name in MODELS:
        for label, inputs in INPUT_SETS.items():
            runs = Parallel(n_jobs=-1)(delayed(nhefs._cross_validated)(name, people, inputs, seed) for seed in range(REPEATS))
            rows[name, label, ""] = _average(outcomes, runs)
            rows[name, label, "overestimate removed"] = _average(outcomes, [corrected(outcomes, run) for run in runs])
            beside[name, label] = _average(outcomes[made_for], [run[made_for] for run in runs])
            gaps[name, label] = differences(outcomes[made_for], np.mean(runs, axis=0)[made_for], calculator)

    print(f"\n1. Everyone, average of {REPEATS} repeats\n{pd.DataFrame(rows).T.round(3).to_string()}")
    print(f"\n2. {made_for.sum():,} people aged {MINIMUM_AGE} to {CALCULATOR_MAXIMUM_AGE}, the ages the calculator was made for")
    print(pd.DataFrame(beside).T.drop(columns=f"met all, of {REPEATS}").round(3).to_string())
    print("\n3. Model minus calculator on the same people (each person's average risk over the repeats, 95% interval)")
    print(pd.concat(gaps).round(3).to_string())


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folder", required=True, help="folder holding nhefs/ and nhanes1/")
    tables = nhefs.load(parser.parse_args(arguments).folder)
    people, _ = nhefs.build_people(tables)
    report(nhefs._cohort(people, nhefs.first_event_years(tables, people, "general_cvd"), YEARS, MINIMUM_AGE))


if __name__ == "__main__":
    main()
