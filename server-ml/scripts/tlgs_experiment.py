"""Experiment: does the Tehran Lipid and Glucose Study reach sensitivity 0.70 and specificity 0.60 at 20%?

Usage (from server-ml/):
    python scripts/tlgs_experiment.py --study data/raw/tlgs/pone.0167623.s003.dta

The file is S3 File of Sardarinia et al. 2016, PLoS ONE 11(12):e0167623 (doi 10.1371/journal.pone.0167623),
free to reuse with credit (CC BY). It holds adults aged 30 or over with no earlier cardiovascular disease.
The outcome is a first heart attack, unstable angina, coronary disease shown on an angiogram, stroke or
cardiovascular death within 10 years, which is wider than the app's own outcome.
Cigarettes per day was not published, so 12 of the app's 14 inputs are used, fasting blood sugar included.

Rules, set before any score was seen:
    - only people who joined in the first phase, because later ones were followed for less than 10 years
    - people lost before 10 years are left out; people who died of something else count as having no event
    - one family in five is held out, and every choice is made on the others
    - a setup must meet both targets in every repeat; the widest age range wins, then the app's own inputs,
      then the larger margin; only that one is used on the held-out people, once
Added after no age range passed (part 2), and also set before any of its scores was seen:
    - the same for people with a risk factor at the first visit (part 5); here the largest group wins
Nothing is saved and the running service is not touched.
"""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.services import framingham_reference, risk_model
from scripts.charls_experiment import CUTOFF, MODELS, TARGET_SENSITIVITY, TARGET_SPECIFICITY, report_row
from scripts.nhefs_experiment import _fit_and_predict, _repeated

COLUMNS = {
    "age1": "age", "sex1": "sex", "curntSmkng1": "current_smoker", "hyperdrug1": "bp_meds", "dm": "diabetes",
    "tc1": "tot_chol", "sbp1": "sys_bp", "dbp1": "dia_bp", "bmi1": "bmi", "HR12": "heart_rate", "fbs1": "glucose",
    "hdl1": "hdl",
}
INPUTS = [name for name in risk_model.FEATURE_COLUMNS if name not in ("cigs_per_day", "prevalent_stroke")]
INPUT_SETS = {"app": INPUTS, "app and HDL": [*INPUTS, "hdl"]}  # HDL is in the published Framingham score
TEN_YEARS = 3652.5  # days
MINIMUM_AGES = (30, 40, 45, 50, 55, 60)
REPEATS = 5
GROUP_AGES = (30, 40, 45, 50)
MINIMUM_EVENTS = 60  # smaller risk groups are not tried


def build_cohort(data: pd.DataFrame, keep_lost: bool = False) -> pd.DataFrame:
    """People from the first phase whose 10-year outcome is known, or everyone if `keep_lost`."""
    people = data[data["phase"] == 1].rename(columns=COLUMNS)
    had_event = (people["CVD1st"] == 1) & (people["CVDsurvival"] <= TEN_YEARS)
    known = had_event | (people["CVDsurvival"] >= TEN_YEARS) | (people["Death"] == 1)
    high_bp = (people["sys_bp"] >= 140) | (people["dia_bp"] >= 90) | (people["bp_meds"] == 1)
    people = people.assign(cvd=had_event.astype(int), prevalent_hyp=high_bp.astype(int))
    people = people[known | keep_lost].dropna(subset=INPUT_SETS["app and HDL"]).reset_index(drop=True)
    return people.astype({name: float for name in INPUT_SETS["app and HDL"]})


def held_out_families(data: pd.DataFrame) -> set:
    """One family in five, the same ones whatever the ages or inputs."""
    families = np.sort(data["cluster_new"].unique())
    return set(np.random.default_rng(42).choice(families, int(0.2 * len(families)), replace=False))


def risk_groups(people: pd.DataFrame) -> dict[str, pd.Series]:
    """Who belongs to each group at the first visit. Blood sugar and cholesterol are in mg/dL."""
    high_bp = people["prevalent_hyp"] == 1
    diabetes = people["diabetes"] == 1
    raised_sugar = diabetes | (people["glucose"] >= 100)
    factors = sum(factor.astype(int) for factor in (
        high_bp, raised_sugar, people["current_smoker"] == 1, people["tot_chol"] >= 240, people["bmi"] >= 30,
    ))
    return {
        "1 or more risk factors": factors >= 1, "2 or more risk factors": factors >= 2,
        "high BP or raised blood sugar": high_bp | raised_sugar, "high BP or diabetes": high_bp | diabetes,
        "high BP": high_bp, "raised blood sugar": raised_sugar, "diabetes": diabetes,
    }


def choose(rows: list[dict], width: Callable[[dict], float] = lambda row: row["minimum_age"]) -> dict | None:
    """The setup to use on the held-out people, by the rules at the top of this file. Lowest `width` wins."""
    passed = [row for row in rows if row["met both"] == REPEATS]

    def margin(row: dict) -> float:
        return min(float(row["sensitivity"]) - TARGET_SENSITIVITY, float(row["specificity"]) - TARGET_SPECIFICITY)

    return min(passed, key=lambda row: (width(row), row["inputs"] != "app", -margin(row)), default=None)


def _search(setups: list[tuple[str, int, str, str]], training: Callable[[int, str], pd.DataFrame]) -> list[dict]:
    """Cross-validates every (model, minimum age, inputs, group) on training people and prints the results."""
    people = {(age, group): training(age, group) for _, age, _, group in setups}
    labels = [f"{name}, {age}+, {inputs}{', ' if group else ''}{group}" for name, age, inputs, group in setups]
    searched = Parallel(n_jobs=-1)(
        delayed(_repeated)(label, name, people[age, group], INPUT_SETS[inputs], REPEATS)
        for label, (name, age, inputs, group) in zip(labels, setups, strict=True)
    )
    rows = [{**row, "name": name, "minimum_age": age, "inputs": inputs, "group": group, "people": len(people[age, group])}
            for row, (name, age, inputs, group) in zip(searched, setups, strict=True)]
    print(pd.DataFrame(rows)[["people", *searched[0]]].to_string(index=False))
    print(f"   {sum(row['met both'] == REPEATS for row in rows)} of {len(rows)} met both targets every time")
    return rows


def _report_held_out(choice: dict, train: pd.DataFrame, test: pd.DataFrame, with_lost: pd.DataFrame) -> None:
    """The chosen setup on the held-out people, then the same model and people in more detail."""
    name, inputs = choice["name"], INPUT_SETS[choice["inputs"]]
    risks, outcomes = _fit_and_predict(name, train, test, inputs), test["cvd"].to_numpy()
    print(f"   {choice['model']}: {len(test):,} people, {outcomes.sum()} events")
    print(pd.DataFrame([report_row(name, outcomes, risks, True)]).to_string(index=False))

    print("   In more detail (no choices are made from this)")
    flagged, details = risks >= CUTOFF, []
    parts = {"men": test["sex"] == 1, "women": test["sex"] == 0, "under 60": test["age"] < 60, "60 or over": test["age"] >= 60,
             "diabetes": test["diabetes"] == 1, "no diabetes": test["diabetes"] == 0}
    for label, part in parts.items():
        had_event, no_event = part & (outcomes == 1), part & (outcomes == 0)
        details.append({
            "group": label, "events found": f"{flagged[had_event].sum()}/{had_event.sum()}",
            "no event, not flagged": f"{(~flagged[no_event]).sum()}/{no_event.sum()}",
        })
    print(pd.DataFrame(details).to_string(index=False))
    others = {
        "people lost early counted as no event": (with_lost, _fit_and_predict(name, train, with_lost, inputs)),
        "published Framingham score instead": (test, framingham_reference.general_cvd_risk(test)),
    }
    print(pd.DataFrame([
        report_row(label, people["cvd"].to_numpy(), values, True) for label, (people, values) in others.items()
    ]).to_string(index=False))


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--study", required=True, help="S3 File of the paper (.dta)")
    args = parser.parse_args(arguments)

    data = pd.read_stata(args.study, convert_categoricals=False)
    held_out = held_out_families(data)

    def select(minimum_age: int, group: str = "", testing: bool = False, keep_lost: bool = False) -> pd.DataFrame:
        people = build_cohort(data, keep_lost)
        wanted = (people["age"] >= minimum_age) & (people["cluster_new"].isin(held_out) == testing)
        if group:
            wanted &= risk_groups(people)[group]
        return people[wanted].reset_index(drop=True)

    def report_choice(choice: dict | None) -> None:
        if choice is None:
            print("   No setup met both targets every time, so the held-out people were not used")
            return
        age, group = choice["minimum_age"], choice["group"]
        testing = select(age, group, testing=True)
        _report_held_out(choice, select(age, group), testing, select(age, group, testing=True, keep_lost=True))

    print("1. Training people")
    training = {age: select(age) for age in MINIMUM_AGES}
    print(pd.DataFrame([
        {"ages": f"{age}+", "people": len(people), "events": people["cvd"].sum(), "observed": f"{people['cvd'].mean():.1%}"}
        for age, people in training.items()
    ]).to_string(index=False))

    print(f"\n2. Training people only, {REPEATS} cross-validations, cut-off {CUTOFF:.0%}")
    rows = _search([(name, age, inputs, "") for age in MINIMUM_AGES for inputs in INPUT_SETS for name in MODELS], select)
    print("\n3. The one choice, on the held-out people")
    report_choice(choose(rows))

    print(f"\n4. Training people with a risk factor (at least {MINIMUM_EVENTS} events)")
    sizes = [{"group": group, "minimum_age": age, "people": len(people), "events": int(people["cvd"].sum()),
              "observed": f"{people['cvd'].mean():.1%}"}
             for group in risk_groups(training[MINIMUM_AGES[0]]) for age in GROUP_AGES for people in [select(age, group)]]
    sizes = [size for size in sizes if size["events"] >= MINIMUM_EVENTS]
    print(pd.DataFrame(sizes).to_string(index=False))

    print(f"\n5. The same people, {REPEATS} cross-validations, cut-off {CUTOFF:.0%}")
    rows = _search([(name, size["minimum_age"], inputs, size["group"])
                    for size in sizes for inputs in INPUT_SETS for name in MODELS], select)
    print("\n6. The one risk group, on the held-out people")
    report_choice(choose(rows, width=lambda row: -row["people"]))


if __name__ == "__main__":
    main()
