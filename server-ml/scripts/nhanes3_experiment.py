"""Experiment: does NHANES III reach 0.70 sensitivity and 0.60 specificity at a 20% cut-off?

NHANES III examined US adults in 1988-94. The CDC linked them to death records up to 2019. The files are
public, need no sign-up and are for statistical use only. All 14 of the service's inputs can be built,
including measured blood glucose (not always fasting).

The outcome is DEATH from heart disease or stroke within 10 years. Heart attacks and strokes that people
survived are not recorded. Unlike the service's data, people with earlier heart disease are included.

Usage (from server-ml/; docs/CVD_Dataset_Options.md lists the files):
    python scripts/nhanes3_experiment.py --folder data/raw/nhanes3

Nothing here touches the running service: models are trained in memory and never saved.
Ages, inputs and models are compared on the training people only. Survey weights are not used.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.model_selection import StratifiedKFold, train_test_split

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.services import risk_model
from scripts.charls_experiment import CUTOFF, MODELS, TARGET_SENSITIVITY, TARGET_SPECIFICITY, report_row, score_at_cutoff
from scripts.nhefs_experiment import read_fixed

# File and the first and last position of each column, from the CDC layouts (adult.sas, lab.sas, exam.sas).
FILES = {
    "deaths": ("NHANES_III_MORT_2019_PUBLIC.dat", {
        "id": (1, 6), "eligible": (15, 15), "died": (16, 16), "cause": (17, 19), "months": (46, 48),
    }),
    "adult": ("adult.dat", {
        "id": (1, 5), "sex": (15, 15), "age": (18, 19), "heart_failure": (1467, 1467), "stroke": (1468, 1468),
        "diabetes": (1561, 1561), "only_pregnant": (1563, 1563), "other_time": (1564, 1564), "high_bp": (1598, 1598),
        "bp_medicine": (1610, 1610), "heart_attack": (1648, 1648), "ever_smoked": (2281, 2281),
        "smokes_now": (2285, 2285), "cigarettes": (2286, 2288),
    }),
    "lab": ("lab.dat", {"id": (1, 5), "cholesterol": (1598, 1600), "hdl": (1622, 1624), "glucose": (1758, 1760), "hba1c": (1861, 1864)}),
    "exam": ("exam.dat", {"id": (1, 5), "pulse": (1386, 1388), "systolic": (1423, 1425), "diastolic": (1428, 1430), "bmi": (1524, 1527)}),
}
HEART_OR_STROKE_DEATH = ("001", "005")  # diseases of heart, cerebrovascular diseases
MONTHS = 120

APP_INPUTS = list(risk_model.FEATURE_COLUMNS)
HISTORY = ["heart_attack", "heart_failure"]  # two questions the app does not ask
INPUT_SETS = {
    "app inputs": APP_INPUTS,
    "app inputs + history": APP_INPUTS + HISTORY,
    "app inputs + history, HDL, HbA1c": APP_INPUTS + HISTORY + ["hdl", "hba1c"],
}
WIDEST_INPUTS = INPUT_SETS["app inputs + history, HDL, HbA1c"]
AGES = (55, 60, 62, 65, 67)

# Named after the comparison on training people and before the held-out people were scored. The first is the main one.
CHOSEN = (
    ("neural_network", 62, "app inputs + history"),
    ("random_forest", 60, "app inputs + history"),
    ("random_forest", 62, "app inputs"),
)


def _number(text: pd.Series, low: float, high: float) -> pd.Series:
    """Missing when blank or outside the range, which also removes codes such as 888."""
    values = pd.to_numeric(text.str.strip(), errors="coerce")
    return values.where(values.between(low, high))


def ten_year_deaths(people: pd.DataFrame) -> pd.Series:
    """1 for a heart or stroke death within 10 years, 0 for none, missing when it cannot be known."""
    months = pd.to_numeric(people["months"], errors="coerce")
    died = (people["died"] == "1") & (months <= MONTHS)
    cause = people["cause"].str.strip()
    unknown = (died & (cause == "")) | (~died & (months < MONTHS))
    return (died & cause.isin(HEART_OR_STROKE_DEATH)).astype(float).mask(unknown)


def load_people(folder: str | Path) -> pd.DataFrame:
    """Everyone the CDC could follow: inputs, earlier disease and the 10-year outcome (missing if unknown)."""
    tables = []
    for file, columns in FILES.values():
        table = read_fixed(Path(folder) / file, columns)
        tables.append(table.assign(id=table["id"].astype(int)))
    people = tables[0]
    for table in tables[1:]:
        people = people.merge(table, on="id", how="inner", validate="one_to_one")
    months = pd.to_numeric(people["months"], errors="coerce")
    kept = (people["eligible"] == "1") & months.notna()
    people = people[kept].reset_index(drop=True)

    systolic, diastolic = _number(people["systolic"], 60, 300), _number(people["diastolic"], 20, 200)
    smokes = (people["ever_smoked"] == "1") & (people["smokes_now"] == "1")
    cigarettes = _number(people["cigarettes"].replace("666", "0"), 0, 150)  # 666: less than one a day
    pregnancy_only = (people["only_pregnant"] == "1") & (people["other_time"] != "1")
    result = pd.DataFrame({
        "sex": people["sex"] == "1",
        "age": _number(people["age"], 17, 90),
        "current_smoker": smokes,
        "cigs_per_day": cigarettes.where(smokes, 0),
        "bp_meds": people["bp_medicine"] == "1",
        "prevalent_stroke": people["stroke"] == "1",
        "prevalent_hyp": (people["high_bp"] == "1") | (systolic >= 140) | (diastolic >= 90),
        "diabetes": (people["diabetes"] == "1") & ~pregnancy_only,
        "tot_chol": _number(people["cholesterol"], 50, 800),
        "sys_bp": systolic,
        "dia_bp": diastolic,
        "bmi": _number(people["bmi"], 10, 90),
        "heart_rate": _number(people["pulse"], 30, 220),
        "glucose": _number(people["glucose"], 30, 800),
        "heart_attack": people["heart_attack"] == "1",
        "heart_failure": people["heart_failure"] == "1",
        "hdl": _number(people["hdl"], 5, 200),
        "hba1c": _number(people["hba1c"], 2.5, 20),
    }).astype(float)
    result.insert(0, "id", people["id"])
    # 2 is "never told". Anything else, including "don't know", means earlier disease cannot be ruled out.
    result["earlier_disease"] = ~(people[["heart_attack", "stroke", "heart_failure"]] == "2").all(axis=1)
    result["cvd"] = ten_year_deaths(people)
    return result


def held_out(people: pd.DataFrame) -> pd.Series:
    """The fifth of people kept away from every comparison.

    People without earlier disease keep the split drawn on 24 December 2026, ages 40 and over with every
    input recorded, because an earlier test already used it. A fifth of everyone else was added later.
    """
    known = people[people["cvd"].notna()]
    first = known[~known["earlier_disease"] & (known["age"] >= 40)].dropna(subset=WIDEST_INPUTS)
    _, chosen = train_test_split(first["id"], test_size=0.2, random_state=42, stratify=first["cvd"].astype(int))
    older = known[known["age"] >= 55]
    random = np.random.RandomState(42)
    groups = older.loc[older["earlier_disease"], "id"], older.loc[~older["earlier_disease"] & ~older["id"].isin(first["id"]), "id"]
    added = [random.choice(group.to_numpy(), round(0.2 * len(group)), replace=False) for group in groups if len(group)]
    return people["id"].isin({*chosen, *(person for group in added for person in group)})


def _group(people: pd.DataFrame, minimum_age: int, inputs: list[str]) -> pd.DataFrame:
    return people[people["cvd"].notna() & (people["age"] >= minimum_age)].dropna(subset=inputs).reset_index(drop=True)


def _fit_and_predict(name: str, train: pd.DataFrame, other: pd.DataFrame, inputs: list[str]) -> np.ndarray:
    return risk_model._build_model(name).fit(train[inputs], train["cvd"]).predict_proba(other[inputs])[:, 1]


def _averages(results: list[dict]) -> dict:
    return {
        **{key: f"{np.mean([result[key] for result in results]):.3f}" for key in ("auc", "sensitivity", "specificity")},
        "met both": f"{sum(result['meets_target'] for result in results)}/{len(results)}",
    }


def compare(people: pd.DataFrame, name: str, minimum_age: int, label: str, repeats: int = 5) -> dict:
    """Repeated cross-validation on training people."""
    inputs, group = INPUT_SETS[label], _group(people, minimum_age, INPUT_SETS[label])
    outcomes, results = group["cvd"].to_numpy(), []
    for seed in range(repeats):
        risks = np.empty(len(group))
        for fit_rows, check_rows in StratifiedKFold(5, shuffle=True, random_state=seed).split(group, outcomes):
            risks[check_rows] = _fit_and_predict(name, group.iloc[fit_rows], group.iloc[check_rows], inputs)
        results.append(score_at_cutoff(outcomes, risks))
    return {"ages": f"{minimum_age}+", "inputs": label, "model": name, "people": len(group), "observed": f"{outcomes.mean():.1%}", **_averages(results)}


def other_split(people: pd.DataFrame, name: str, minimum_age: int, inputs: list[str], seed: int) -> tuple[dict, dict]:
    """One other random split: the result for everyone, and for those without earlier disease."""
    group = _group(people, minimum_age, inputs)
    train, test = train_test_split(group, test_size=0.2, random_state=1000 + seed, stratify=group["cvd"])
    risks, outcomes, clear = _fit_and_predict(name, train, test, inputs), test["cvd"].to_numpy(), ~test["earlier_disease"].to_numpy()
    return score_at_cutoff(outcomes, risks), score_at_cutoff(outcomes[clear], risks[clear])


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folder", required=True, help="folder holding the four CDC files")
    parser.add_argument("--splits", type=int, default=100, help="other random splits to try in part 3")
    args = parser.parse_args(arguments)

    people = load_people(args.folder)
    in_test = held_out(people)
    training, testing = people[~in_test], people[in_test]
    older = people[people["age"] >= CHOSEN[0][1]]
    print("NHANES III, US adults examined in 1988-94, deaths to 2019")
    print(f"   {len(older):,} aged {CHOSEN[0][1]}+ who could be followed; 10-year outcome unknown for {int(older['cvd'].isna().sum())}")
    print(f"   {len(_group(people, CHOSEN[0][1], APP_INPUTS)):,} of them have every app input and a known outcome")
    print(f"   Outcome: death from heart disease or stroke within 10 years. Cut-off {CUTOFF:.0%}, "
          f"target: sensitivity {TARGET_SENSITIVITY:.2f}, specificity {TARGET_SPECIFICITY:.2f}")

    print("\n1. Training people only, five cross-validations each")
    compared = Parallel(n_jobs=4)(
        delayed(compare)(training, name, age, label) for age in AGES for label in INPUT_SETS for name in MODELS
    )
    print(pd.DataFrame(compared).to_string(index=False))

    print("\n2. Held-out people (95% intervals in brackets); the first choice is the main one")
    for name, age, label in CHOSEN:
        inputs = INPUT_SETS[label]
        train, test = _group(training, age, inputs), _group(testing, age, inputs)
        risks, clear, ages = _fit_and_predict(name, train, test, inputs), ~test["earlier_disease"], test["age"]
        groups = {
            "everyone": clear | ~clear, "no earlier disease": clear, "earlier disease": ~clear,
            f"{age}-69": ages < 70, "70-79": ages.between(70, 79), "80+": ages >= 80, "men": test["sex"] == 1, "women": test["sex"] == 0,
        }
        rows = [report_row(group, test.loc[chosen, "cvd"].to_numpy(), risks[chosen.to_numpy()], True) for group, chosen in groups.items()]
        print(f"   {name}, {age}+, {label}: trained on {len(train):,}\n{pd.DataFrame(rows).to_string(index=False)}")

    print(f"\n3. {args.splits} other random splits of everyone (people used above are included, so this only shows how stable it is)")
    name, age, label = CHOSEN[0]
    checks = {
        "main choice": (name, age, INPUT_SETS[label]), "main choice without glucose": (name, age, [c for c in INPUT_SETS[label] if c != "glucose"]),
        "age and sex only": (name, age, ["age", "sex"]), "app inputs only (random forest)": ("random_forest", 62, APP_INPUTS),
    }
    rows = []
    for title, choice in checks.items():
        results = Parallel(n_jobs=4)(delayed(other_split)(people, *choice, seed) for seed in range(args.splits))
        rows += [{"": title, "people": "everyone", **_averages([row[0] for row in results])},
                 {"": title, "people": "no earlier disease", **_averages([row[1] for row in results])}]
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main()
