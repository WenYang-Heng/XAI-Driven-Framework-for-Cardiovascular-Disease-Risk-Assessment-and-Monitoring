"""Experiment: does the NHANES III model still pass at a 20% cut-off on people examined in 1999-2008?

These are different US adults, examined 5 to 20 years after NHANES III and linked to death records up to
2019. The files are public, need no sign-up and are for statistical use only. The inputs and the outcome
(DEATH from heart disease or stroke within 10 years) are coded as in scripts/nhanes3_experiment.py.

Age is recorded as 85 for everyone older (80 in 2007-08), and glucose is not always fasting.

Usage (from server-ml/; docs/CVD_Dataset_Options.md lists the files):
    python scripts/nhanes1999_experiment.py --nhanes3 data/raw/nhanes3 --folder data/raw/nhanes1999

"Corrected" rows show the same model after its risks are moved to match how often the outcome happened.
A pass that disappears there came from the model overestimating risk, not from a real 20% line.

Nothing here touches the running service: models are trained in memory and never saved.
Survey weights are not used.
"""

import argparse
import sys
from functools import reduce
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts import nhanes3_experiment as nhanes3
from scripts.charls_experiment import CUTOFF, MODELS, report_row
from scripts.nhanes3_experiment import CHOSEN, INPUT_SETS, WIDEST_INPUTS
from scripts.nhefs_experiment import read_fixed

ANSWERS = ["DEMO", "BPX", "BMX", "BPQ", "DIQ", "MCQ", "SMQ"]
FILES = {
    "1999_2000": [*ANSWERS, "LAB13", "LAB18", "LAB10"],
    "2001_2002": [f"{name}_B" for name in (*ANSWERS, "L13", "L40", "L10")],
    "2003_2004": [f"{name}_C" for name in (*ANSWERS, "L13", "L40", "L10")],
    "2005_2006": [f"{name}_D" for name in (*ANSWERS, "TCHOL", "HDL", "BIOPRO", "GHB")],
    "2007_2008": [f"{name}_E" for name in (*ANSWERS, "TCHOL", "HDL", "BIOPRO", "GHB")],
}
SYSTOLIC, DIASTOLIC = ([f"{name}{reading}" for reading in range(1, 5)] for name in ("BPXSY", "BPXDI"))
CIGARETTES = ["SMD070", "SMD650", "SMD090"]  # a day; which one was asked depends on the year
HDL = ["LBDHDL", "LBXHDD", "LBDHDD"]
COLUMNS = [
    "SEQN", "RIAGENDR", "RIDAGEYR", "BPQ020", "BPQ050A", "DIQ010", "MCQ160B", "MCQ160E", "MCQ160F", "SMQ020", "SMQ040",
    "BPXPLS", "BMXBMI", "LBXTC", "LBXSGL", "LBXGH", *SYSTOLIC, *DIASTOLIC, *CIGARETTES, *HDL,
]


def _within(values: pd.DataFrame | pd.Series, low: float, high: float) -> pd.DataFrame | pd.Series:
    """Missing when outside the range, which also removes codes such as 777 and 999."""
    return values.where((values >= low) & (values <= high))


def code_people(raw: pd.DataFrame) -> pd.DataFrame:
    """Everyone examined whom the CDC could follow, with the same columns as the NHANES III experiment."""
    followed = (raw["eligible"] == "1") & pd.to_numeric(raw["months"], errors="coerce").notna()
    raw = raw[followed].reset_index(drop=True)
    answers = raw.reindex(columns=COLUMNS).apply(pd.to_numeric)

    systolic = _within(answers[SYSTOLIC], 60, 300).mean(axis=1)
    diastolic = _within(answers[DIASTOLIC], 20, 200).mean(axis=1)
    smokes = (answers["SMQ020"] == 1) & answers["SMQ040"].isin([1, 2])
    result = pd.DataFrame({
        "sex": answers["RIAGENDR"] == 1,
        "age": answers["RIDAGEYR"],
        "current_smoker": smokes,
        "cigs_per_day": _within(answers[CIGARETTES], 0, 150).bfill(axis=1).iloc[:, 0].where(smokes, 0),
        "bp_meds": answers["BPQ050A"] == 1,
        "prevalent_stroke": answers["MCQ160F"] == 1,
        "prevalent_hyp": (answers["BPQ020"] == 1) | (systolic >= 140) | (diastolic >= 90),
        "diabetes": answers["DIQ010"] == 1,  # the question already leaves out pregnancy
        "tot_chol": _within(answers["LBXTC"], 50, 800),
        "sys_bp": systolic,
        "dia_bp": diastolic,
        "bmi": _within(answers["BMXBMI"], 10, 90),
        "heart_rate": _within(answers["BPXPLS"], 30, 220),
        "glucose": _within(answers["LBXSGL"], 30, 800),
        "heart_attack": answers["MCQ160E"] == 1,
        "heart_failure": answers["MCQ160B"] == 1,
        "hdl": _within(answers[HDL].bfill(axis=1).iloc[:, 0], 5, 200),
        "hba1c": _within(answers["LBXGH"], 2.5, 20),
    }).astype(float)
    result.insert(0, "id", answers["SEQN"].astype(int))
    result["earlier_disease"] = ~(answers[["MCQ160E", "MCQ160F", "MCQ160B"]] == 2).all(axis=1)
    result["cvd"] = nhanes3.ten_year_deaths(raw)
    return result


def load_people(folder: str | Path) -> pd.DataFrame:
    cycles = []
    for years, files in FILES.items():
        tables = [pd.read_sas(Path(folder) / f"{name}.xpt", format="xport") for name in files]
        tables = [table[table.columns.intersection(COLUMNS)].astype({"SEQN": int}) for table in tables]
        deaths = read_fixed(Path(folder) / f"NHANES_{years}_MORT_2019_PUBLIC.dat", nhanes3.FILES["deaths"][1])
        deaths = deaths.rename(columns={"id": "SEQN"}).astype({"SEQN": int})
        merged = reduce(lambda left, right: left.merge(right, on="SEQN", how="left", validate="one_to_one"), tables, deaths)
        cycles.append(code_people(merged).assign(years=years))
    return pd.concat(cycles, ignore_index=True)


def corrected(outcomes: np.ndarray, risks: np.ndarray) -> np.ndarray:
    """Risks moved up or down to match how often the outcome happened. Nobody's own outcome is used for their risk."""
    risks = np.clip(risks, 1e-4, 1 - 1e-4)
    log_odds = np.log(risks / (1 - risks)).reshape(-1, 1)
    folds = StratifiedKFold(10, shuffle=True, random_state=42)
    return cross_val_predict(LogisticRegression(C=1e6), log_odds, outcomes, cv=folds, method="predict_proba")[:, 1]


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--nhanes3", required=True, help="folder holding the four NHANES III files")
    parser.add_argument("--folder", required=True, help="folder holding the 1999-2008 files")
    args = parser.parse_args(arguments)

    earlier, people = nhanes3.load_people(args.nhanes3), load_people(args.folder)
    training = earlier[~nhanes3.held_out(earlier)]
    print("1. The NHANES III models, unchanged, on people examined in 1999-2008 (95% intervals in brackets)")
    print(f"   Outcome: death from heart disease or stroke within 10 years. Cut-off {CUTOFF:.0%}")
    for name, age, label in CHOSEN:
        inputs = INPUT_SETS[label]
        train, test = nhanes3._group(training, age, inputs), nhanes3._group(people, age, inputs)
        risks, clear = nhanes3._fit_and_predict(name, train, test, inputs), ~test["earlier_disease"]
        groups = {"everyone": clear | ~clear, "no earlier disease": clear, "earlier disease": ~clear,
                  **{years: test["years"] == years for years in FILES}}
        rows = []
        for group, chosen in groups.items():
            outcomes, group_risks = test.loc[chosen, "cvd"].to_numpy(), risks[chosen.to_numpy()]
            rows.append(report_row(group, outcomes, group_risks, True))
            if group in ("everyone", "no earlier disease"):
                rows.append(report_row(f"{group}, corrected", outcomes, corrected(outcomes, group_risks), True))
        near = np.abs(risks - CUTOFF) <= 0.03
        print(f"\n   {name}, {age}+, {label}: trained on {len(train):,} NHANES III people\n{pd.DataFrame(rows).to_string(index=False)}")
        print(f"   Of {near.sum():,} people predicted 17-23%, {test.loc[near, 'cvd'].mean():.1%} had the outcome")

    print("\n2. Trained and checked inside 1999-2008 only, three cross-validations each")
    compared = Parallel(n_jobs=4)(
        delayed(nhanes3.compare)(people, name, age, label, 3)
        for age in (62, 65, 67, 70, 72, 75) for label in ("app inputs", "app inputs + history") for name in MODELS
    )
    print(pd.DataFrame(compared).to_string(index=False))


if __name__ == "__main__":
    main()
