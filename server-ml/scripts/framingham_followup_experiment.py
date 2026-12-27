"""Experiment: does a longer follow-up reach sensitivity 0.70 and specificity 0.60 at the 20% cut-off?

Usage (from server-ml/):
    python scripts/framingham_followup_experiment.py --teaching data/raw/framingham_teaching.csv

The app's data is the first exam of this file. The inputs are the app's own, blood sugar included, without
previous stroke, because people who already had heart disease or a stroke are left out.
The outcome is a first heart attack, stroke, coronary death or angina within the follow-up period. People who
died of something else count as not having had one.

Follow-up lengths and models are compared on training people only. Held-out people are used once, for those
that met both targets in every repeat. This is not a 10-year risk, so the 10-year risk bands do not carry over.
Nothing is saved and the running service is not touched.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.charls_experiment import CUTOFF, report_row
from scripts.nhefs_experiment import _fit_and_predict, _repeated
from scripts.teaching_dataset_experiment import FEATURE_SETS, load_teaching

INPUTS = FEATURE_SETS["current 13"]
YEARS = (10, 12, 14, 15, 16, 17, 18, 20)
MODELS = ("logistic_regression", "random_forest")
REPEATS = 5  # a choice must meet both targets in every repeat of the cross-validation
AGE_GROUPS = ((30, 44), (45, 54), (55, 75))


def build_cohort(data: pd.DataFrame, years: int) -> pd.DataFrame:
    """People at their first exam with no earlier heart disease or stroke, and whether they had an event."""
    people = data[(data["PERIOD"] == 1) & (data["PREVCHD"] == 0) & (data["prevalent_stroke"] == 0)]
    people = people.dropna(subset=INPUTS).reset_index(drop=True)
    events = [
        (people[event] == 1) & (people[day] > people["TIME"]) & (people[day] - people["TIME"] <= years * 365.25)
        for event, day in (("CVD", "TIMECVD"), ("ANYCHD", "TIMECHD"))
    ]
    return people.assign(**{name: people[name].astype(float) for name in INPUTS}, cvd=(events[0] | events[1]).astype(int))


def held_out_people(data: pd.DataFrame) -> set:
    """One in five participants, the same ones whatever the follow-up length."""
    people = np.sort(data["RANDID"].unique())
    return set(np.random.default_rng(42).choice(people, int(0.2 * len(people)), replace=False))


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--teaching", required=True, help="Framingham teaching file (.csv)")
    args = parser.parse_args(arguments)

    data = load_teaching(args.teaching)
    held_out = held_out_people(data)

    def split(years: int) -> tuple[pd.DataFrame, pd.DataFrame]:
        people = build_cohort(data, years)
        testing = people["RANDID"].isin(held_out)
        return people[~testing].reset_index(drop=True), people[testing].reset_index(drop=True)

    choices = {f"{name}, {years} years": (name, years) for years in YEARS for name in MODELS}
    print(f"1. Training people only, {REPEATS} cross-validations, cut-off {CUTOFF:.0%}")
    searched = Parallel(n_jobs=4)(
        delayed(_repeated)(label, name, split(years)[0], INPUTS, REPEATS) for label, (name, years) in choices.items()
    )
    print(pd.DataFrame(searched).to_string(index=False))

    passed = [row["model"] for row in searched if row["met both"] == REPEATS]
    print(f"\n2. The {len(passed)} that met both targets every time, on the held-out people")
    results, ages = [], []
    for label in passed:
        name, years = choices[label]
        train, test = split(years)
        risks, outcomes = _fit_and_predict(name, train, test, INPUTS), test["cvd"].to_numpy()
        results.append(report_row(label, outcomes, risks, True))
        flagged = risks >= CUTOFF
        for low, high in AGE_GROUPS:
            group = test["age"].between(low, high).to_numpy()
            had_event, no_event = group & (outcomes == 1), group & (outcomes == 0)
            ages.append({
                "model": label, "ages": f"{low}-{high}",
                "events found": f"{flagged[had_event].sum()}/{had_event.sum()}",
                "no event, not flagged": f"{(~flagged[no_event]).sum()}/{no_event.sum()}",
                "flagged": f"{flagged[group].sum()}/{group.sum()}",
            })
    if results:
        print(pd.DataFrame(results).to_string(index=False))
        print("\n3. The same people by age")
        print(pd.DataFrame(ages).to_string(index=False))
    else:
        print("   None did.")


if __name__ == "__main__":
    main()
