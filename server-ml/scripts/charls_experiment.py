"""Experiment: does a CHARLS cohort reach 0.70 sensitivity and 0.60 specificity at a 20% cut-off?

CHARLS is the China Health and Retirement Longitudinal Study: adults 45 and older, first examined in
2011 and interviewed again in 2013, 2015, 2018 and 2020. The outcome here is a first heart disease or
stroke that the person says a doctor diagnosed. That is broader than the service's outcome (MI, fatal
CHD or stroke) and covers 7 years (to 2018) or 9 years (to 2020), not 10.

Usage (from server-ml/; the files need a CHARLS account and must not be committed or shared):
    python scripts/charls_experiment.py \
        --harmonized data/raw/charls/H_CHARLS_D_Data.dta \
        --blood data/raw/charls/Blood_20140429.dta \
        --wave5 data/raw/charls/Health_Status_and_Functioning.dta   # 2020 file; optional

Nothing here touches the running service: models are trained in memory and never saved.
Variable names come from the Harmonized CHARLS version D codebook, the 2011 blood data guide and the
2020 questionnaire (items DA002 and DA003; disease 7 is heart disease, 8 is stroke).
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.services import risk_model

CUTOFF = 0.20
TARGET_SENSITIVITY, TARGET_SPECIFICITY = 0.70, 0.60
MODELS = ["logistic_regression", "random_forest", "xgboost", "neural_network"]  # the first is the default
MINIMUM_AGE = 45
PLAUSIBLE_BMI = (10, 70)  # the released file holds values from 0 to 2,755

# CHARLS column -> the service's input name. Everything is measured at the 2011 baseline.
HARMONIZED_INPUTS = {
    "ragender": "sex", "r1agey": "age", "r1smoken": "current_smoker", "r1smokef": "cigs_per_day",
    "r1rxhibp": "bp_meds", "r1hibpe": "prevalent_hyp", "r1diabe": "diabetes", "r1systo": "sys_bp",
    "r1diasto": "dia_bp", "r1mbmi": "bmi", "r1pulse": "heart_rate",
}
BLOOD_INPUTS = {"newcho": "tot_chol", "newglu": "glucose"}  # both in mg/dL
INPUTS = [name for name in risk_model.FEATURE_COLUMNS if name != "prevalent_stroke"]  # nobody here has had one

BASELINE_DISEASE = ["r1hearte", "r1stroke"]
LATER_DISEASE = [f"r{wave}{disease}" for wave in (2, 3, 4) for disease in ("hearte", "stroke")]
LAST_HARMONIZED_DISEASE = ["r4hearte", "r4stroke"]
WAVE5_DISEASES = (7, 8)

HARMONIZED_COLUMNS = ["id", "id_w1", "householdid", *HARMONIZED_INPUTS, *BASELINE_DISEASE, *LATER_DISEASE]
BLOOD_COLUMNS = ["id", *BLOOD_INPUTS]
WAVE5_COLUMNS = ["id", *(f"{item}_{disease}_" for item in ("da002", "da003") for disease in WAVE5_DISEASES)]


def read_stata_columns(path: str | Path, columns: list[str]) -> pd.DataFrame:
    """Only the named columns, in lower case. Stata's special missing codes (.d, .m, .r) become NaN."""
    with pd.read_stata(path, iterator=True) as reader:
        in_file = {name.lower(): name for name in reader.variable_labels()}
    missing = [column for column in columns if column not in in_file]
    if missing:
        raise ValueError(f"{Path(path).name} has no column named: {', '.join(missing)}")
    data = pd.read_stata(path, columns=[in_file[column] for column in columns], convert_categoricals=False)
    return data.rename(columns=str.lower)[columns]


def _later_disease(people: pd.DataFrame, wave5: pd.DataFrame | None) -> tuple[pd.Series, pd.Series]:
    """(reported a disease after baseline, said no to both at the last interview); a person who fits
    neither was not seen at the last interview, or did not answer."""
    reported = (people[LATER_DISEASE] == 1).any(axis=1)
    if wave5 is None:
        last = people[LAST_HARMONIZED_DISEASE]
        return reported & last.notna().any(axis=1), ~reported & (last == 0).all(axis=1)

    wave5 = wave5.drop_duplicates("id").set_index("id")
    answers = wave5.reindex(people["id"]).set_index(people.index)
    seen = people["id"].isin(wave5.index)
    for disease in WAVE5_DISEASES:
        # DA003: ever told by a doctor. DA002 is asked about disease reported earlier; 99 means they did not have it.
        reported |= (answers[f"da003_{disease}_"] == 1) | answers[f"da002_{disease}_"].isin([1, 2, 3])
    said_no = (answers[[f"da003_{disease}_" for disease in WAVE5_DISEASES]] == 2).all(axis=1)
    return seen & reported, seen & ~reported & said_no


def build_cohort(
    harmonized: pd.DataFrame, blood: pd.DataFrame, wave5: pd.DataFrame | None = None
) -> tuple[pd.DataFrame, dict[str, int]]:
    """One row per usable person (id, household, inputs, cvd), and how many people were left at each step."""
    people = harmonized.merge(blood.rename(columns={"id": "id_w1"}), on="id_w1", how="left", validate="many_to_one")
    people = people[people["r1agey"].notna()]
    counts = {"interviewed in 2011": len(people)}

    people = people[(people["r1agey"] >= MINIMUM_AGE) & (people[BASELINE_DISEASE] == 0).all(axis=1)]
    counts["45 or older, no heart disease or stroke"] = len(people)

    people = people.rename(columns=HARMONIZED_INPUTS | BLOOD_INPUTS)
    people["sex"] = people["sex"].map({1: 1, 2: 0})  # CHARLS: 1 man, 2 woman
    people["bmi"] = people["bmi"].where(people["bmi"].between(*PLAUSIBLE_BMI))
    people = people.dropna(subset=INPUTS)
    counts["all 13 inputs recorded"] = len(people)

    event, no_event = _later_disease(people, wave5)
    people = people.assign(cvd=event.astype(int))[event | no_event]
    counts["seen at the last interview"] = len(people)

    people[INPUTS] = people[INPUTS].astype(float)
    return people[["id", "householdid", *INPUTS, "cvd"]].reset_index(drop=True), counts


def score_at_cutoff(outcomes: np.ndarray, risks: np.ndarray, cutoff: float = CUTOFF) -> dict:
    flagged = risks >= cutoff
    sensitivity = float(flagged[outcomes == 1].mean())
    specificity = float((~flagged[outcomes == 0]).mean())
    return {
        "auc": float(roc_auc_score(outcomes, risks)),
        "sensitivity": sensitivity,
        "specificity": specificity,
        "flagged": float(flagged.mean()),
        "mean_risk": float(risks.mean()),
        "observed": float(outcomes.mean()),
        "meets_target": sensitivity >= TARGET_SENSITIVITY and specificity >= TARGET_SPECIFICITY,
    }


def _intervals(outcomes: np.ndarray, risks: np.ndarray, repeats: int = 2000) -> dict[str, str]:
    """95% bootstrap intervals, resampling people with and without an event separately."""
    rng = np.random.default_rng(42)
    flagged = risks >= CUTOFF
    draws = {
        "sensitivity": rng.choice(flagged[outcomes == 1], (repeats, int(outcomes.sum()))).mean(axis=1),
        "specificity": rng.choice(~flagged[outcomes == 0], (repeats, int((outcomes == 0).sum()))).mean(axis=1),
    }
    return {name: "{:.2f}-{:.2f}".format(*np.percentile(values, [2.5, 97.5])) for name, values in draws.items()}


def _household_folds() -> StratifiedGroupKFold:
    """Couples stay on the same side of every split."""
    return StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)


def _fit_and_predict(name: str, train: pd.DataFrame, other: pd.DataFrame) -> np.ndarray:
    return risk_model._build_model(name).fit(train[INPUTS], train["cvd"]).predict_proba(other[INPUTS])[:, 1]


def report_row(label: str, outcomes: np.ndarray, risks: np.ndarray, with_intervals: bool) -> dict:
    result = score_at_cutoff(outcomes, risks)
    ranges = _intervals(outcomes, risks) if with_intervals else {}
    return {
        "model": label,
        "AUC": f"{result['auc']:.3f}",
        "sensitivity": f"{result['sensitivity']:.3f}" + (f" ({ranges['sensitivity']})" if ranges else ""),
        "specificity": f"{result['specificity']:.3f}" + (f" ({ranges['specificity']})" if ranges else ""),
        "flagged": f"{result['flagged']:.0%}",
        "average risk": f"{result['mean_risk']:.1%}",
        "observed": f"{result['observed']:.1%}",
        "meets both": "yes" if result["meets_target"] else "no",
    }


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--harmonized", required=True, help="Harmonized CHARLS version D (.dta)")
    parser.add_argument("--blood", required=True, help="2011 blood data (.dta)")
    parser.add_argument("--wave5", help="2020 Health_Status_and_Functioning (.dta); without it, follow-up ends in 2018")
    args = parser.parse_args(arguments)

    cohort, counts = build_cohort(
        read_stata_columns(args.harmonized, HARMONIZED_COLUMNS),
        read_stata_columns(args.blood, BLOOD_COLUMNS),
        read_stata_columns(args.wave5, WAVE5_COLUMNS) if args.wave5 else None,
    )
    print(f"CHARLS, first heart disease or stroke within {'9 years (2020)' if args.wave5 else '7 years (2018)'}")
    for step, people in counts.items():
        print(f"   {people:>6,}  {step}")
    print(f"   {int(cohort['cvd'].sum()):>6,}  had an event ({cohort['cvd'].mean():.1%})\n")

    train_rows, test_rows = next(_household_folds().split(cohort, cohort["cvd"], cohort["householdid"]))
    train, test = cohort.iloc[train_rows].reset_index(drop=True), cohort.iloc[test_rows].reset_index(drop=True)

    validated, tested = [], []
    for name in MODELS:
        risks = np.empty(len(train))
        for fit_rows, check_rows in _household_folds().split(train, train["cvd"], train["householdid"]):
            risks[check_rows] = _fit_and_predict(name, train.iloc[fit_rows], train.iloc[check_rows])
        validated.append(report_row(name, train["cvd"].to_numpy(), risks, with_intervals=False))
        tested.append(report_row(name, test["cvd"].to_numpy(), _fit_and_predict(name, train, test), with_intervals=True))

    target = f"target: sensitivity {TARGET_SENSITIVITY:.2f}, specificity {TARGET_SPECIFICITY:.2f}"
    print(f"1. Trained on CHARLS, 5-fold cross-validation on {len(train):,} people, {CUTOFF:.0%} cut-off ({target})")
    print(pd.DataFrame(validated).to_string(index=False))
    print(f"\n2. The same models on {len(test):,} held-out people (95% intervals in brackets)")
    print(pd.DataFrame(tested).to_string(index=False))

    print(f"\n3. The current Framingham models, unchanged, on all {len(cohort):,} CHARLS people")
    unchanged = []
    for name in MODELS:
        saved = risk_model._load_model_artifact(name)
        if saved is not None:
            everyone = cohort.assign(prevalent_stroke=0.0)[risk_model.FEATURE_COLUMNS]
            unchanged.append(report_row(name, cohort["cvd"].to_numpy(), saved.predict_proba(everyone)[:, 1], with_intervals=True))
    print(pd.DataFrame(unchanged).to_string(index=False) if unchanged else "   No saved models found; skipped.")


if __name__ == "__main__":
    main()
