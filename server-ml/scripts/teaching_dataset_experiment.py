"""Experiment: is the full NHLBI Framingham teaching dataset a better basis than the Kaggle extract?

Usage (from server-ml/):
    python scripts/teaching_dataset_experiment.py \
        --teaching data/raw/framingham_teaching.csv \
        --kaggle app/resources/framingham.csv \
        --export data/raw/framingham_exam1_outcomes.csv

What it does
1. Shows how the Kaggle `TenYearCHD` label was derived from the teaching data.
2. Builds clean baseline cohorts (people free of the disease at the exam) and proper
   10-year outcomes from the event dates.
3. Evaluates logistic regression on each cohort/outcome/feature set with repeated
   stratified 5-fold cross-validation (grouped by participant when exams are pooled).
4. Repeats the service's own check (80/20 split, random_state=42) for the old and new labels.
5. With --export, writes the Kaggle file again with the corrected outcome columns added.

Only pandas, numpy and scikit-learn are needed. Nothing here touches the running service.
"""

import argparse
import warnings

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import RepeatedStratifiedKFold, StratifiedGroupKFold, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")

TEN_YEARS = 3652  # days
REPEATS, FOLDS = 5, 5

# Teaching-dataset column -> name used in server-ml
RENAME = {
    "SEX": "sex", "AGE": "age", "CURSMOKE": "current_smoker", "CIGPDAY": "cigs_per_day",
    "BPMEDS": "bp_meds", "PREVSTRK": "prevalent_stroke", "PREVHYP": "prevalent_hyp",
    "DIABETES": "diabetes", "TOTCHOL": "tot_chol", "SYSBP": "sys_bp", "DIABP": "dia_bp",
    "BMI": "bmi", "HEARTRTE": "heart_rate", "GLUCOSE": "glucose", "HDLC": "hdl", "LDLC": "ldl",
}

FEATURE_SETS = {
    # the service's current inputs (previous stroke is dropped where those patients are excluded)
    "current 13": ["sex", "age", "current_smoker", "cigs_per_day", "bp_meds", "prevalent_hyp", "diabetes",
                   "tot_chol", "sys_bp", "dia_bp", "bmi", "heart_rate", "glucose"],
    # the smallest set that matched the full model in the earlier benchmark
    "core 8": ["age", "sex", "sys_bp", "cigs_per_day", "glucose", "tot_chol", "bp_meds", "diabetes"],
    # no glucose, so far fewer rows are lost to missing values
    "office 8": ["age", "sex", "sys_bp", "bp_meds", "cigs_per_day", "diabetes", "tot_chol", "bmi"],
}

# Framingham General CVD score, office-based (BMI) model: D'Agostino et al., Circulation 2008.
# Same coefficients as app/services/framingham_reference.py.
FRS = {
    1: dict(age=3.11296, bmi=0.79277, u=1.85508, t=1.92672, sm=0.70953, dm=0.53160, s0=0.88431, c=23.9388),
    0: dict(age=2.72107, bmi=0.51125, u=2.81291, t=2.88267, sm=0.61868, dm=0.77763, s0=0.94833, c=26.0145),
}


def load_teaching(path: str) -> pd.DataFrame:
    data = pd.read_csv(path).rename(columns=RENAME)
    data["sex"] = (data["sex"] == 1).astype(int)  # teaching file: 1 = male, 2 = female
    return data


def outcome(data: pd.DataFrame, event: str, time: str) -> pd.Series:
    """Event recorded within 10 years of this exam. TIME is the exam's own day number."""
    return ((data[event] == 1) & (data[time] > data["TIME"]) & (data[time] - data["TIME"] <= TEN_YEARS)).astype(int)


def framingham_bmi_score(X: pd.DataFrame) -> np.ndarray:
    risks = []
    for row in X.itertuples(index=False):
        c = FRS[int(row.sex)]
        sbp_beta = c["t"] if row.bp_meds == 1 else c["u"]
        linear = (c["age"] * np.log(row.age) + c["bmi"] * np.log(row.bmi) + sbp_beta * np.log(row.sys_bp)
                  + c["sm"] * row.current_smoker + c["dm"] * row.diabetes)
        risks.append(1 - c["s0"] ** np.exp(linear - c["c"]))
    return np.asarray(risks)


def model():
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000))


def splits(y: pd.Series, groups: pd.Series | None):
    """Repeated stratified 5-fold; kept at participant level when a person appears more than once."""
    if groups is None or groups.nunique() == len(groups):
        yield from RepeatedStratifiedKFold(n_splits=FOLDS, n_repeats=REPEATS, random_state=1).split(y, y)
    else:
        for repeat in range(REPEATS):
            yield from StratifiedGroupKFold(n_splits=FOLDS, shuffle=True, random_state=repeat).split(y, y, groups)


def evaluate(label: str, cohort: pd.DataFrame, y_col: str, features: list[str], grouped: bool = False) -> dict:
    rows = cohort.dropna(subset=features).reset_index(drop=True)
    X, y = rows[features].astype(float), rows[y_col].astype(int)
    groups = rows["RANDID"] if grouped else None

    aucs, briers = [], []
    out_of_fold = np.full(len(y), np.nan)  # predictions from the first repeat, for the band table
    for index, (train, valid) in enumerate(splits(y, groups)):
        fitted = model().fit(X.iloc[train], y.iloc[train])
        predicted = fitted.predict_proba(X.iloc[valid])[:, 1]
        aucs.append(roc_auc_score(y.iloc[valid], predicted))
        briers.append(brier_score_loss(y.iloc[valid], predicted))
        if index < FOLDS:
            out_of_fold[valid] = predicted

    bands = {}
    for name, low, high in [("low", 0.0, 0.10), ("moderate", 0.10, 0.20), ("high", 0.20, 1.01)]:
        inside = (out_of_fold >= low) & (out_of_fold < high)
        bands[name] = (int(inside.sum()), float(y[inside].mean()) if inside.any() else float("nan"))
    flagged = out_of_fold >= 0.20
    sensitivity = float(y[flagged].sum() / y.sum())
    specificity = float(((~flagged) & (y == 0)).sum() / (y == 0).sum())

    has_frs = all(c in rows for c in ["bmi", "current_smoker", "bp_meds"]) and rows[["bmi", "current_smoker", "bp_meds"]].notna().all().all()
    reference = roc_auc_score(y, framingham_bmi_score(rows)) if has_frs else float("nan")

    return {
        "Cohort / outcome / inputs": label, "n": len(y), "events": int(y.sum()), "rate %": round(100 * y.mean(), 1),
        "CV AUC": f"{np.mean(aucs):.3f} ± {np.std(aucs):.3f}", "Brier": round(float(np.mean(briers)), 4),
        "published FRS AUC": round(reference, 3),
        "obs % in low/mod/high": " / ".join(f"{100 * rate:.1f}" for _, rate in bands.values()),
        "n in low/mod/high": " / ".join(str(n) for n, _ in bands.values()),
        "sens/spec @20%": f"{sensitivity:.2f} / {specificity:.2f}",
    }


def fixed_split_check(label: str, cohort: pd.DataFrame, y_col: str, features: list[str]) -> None:
    """The service's own evaluation: one stratified 80/20 split with random_state=42."""
    rows = cohort.dropna(subset=features).reset_index(drop=True)
    X, y = rows[features].astype(float), rows[y_col].astype(int)
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)
    fitted = model().fit(X_train, y_train)
    train_risk, test_risk = fitted.predict_proba(X_train)[:, 1], fitted.predict_proba(X_test)[:, 1]

    outcomes = y_test.to_numpy()
    rng = np.random.default_rng(0)
    resampled = []
    for _ in range(2000):
        index = rng.integers(0, len(outcomes), len(outcomes))
        if outcomes[index].min() != outcomes[index].max():
            resampled.append(roc_auc_score(outcomes[index], test_risk[index]))
    low, high = np.percentile(resampled, [2.5, 97.5])
    print(f"   {label}: test AUC {roc_auc_score(y_test, test_risk):.3f} (95% CI {low:.3f}-{high:.3f}), {int(y.sum())} events in {len(y):,} rows")
    for name, lower, upper in [("low <10%", 0.0, 0.10), ("moderate 10-20%", 0.10, 0.20), ("high >=20%", 0.20, 1.01)]:
        cells = []
        for risk, truth in [(train_risk, y_train.to_numpy()), (test_risk, outcomes)]:
            inside = (risk >= lower) & (risk < upper)
            cells.append(f"{100 * truth[inside].mean():4.1f}% of {int(inside.sum()):4d}")
        print(f"      {name:16s} observed in training {cells[0]} | in check group {cells[1]}")
    for cut in (0.10, 0.20):
        flagged = test_risk >= cut
        print(f"      cut-off {int(cut * 100)}%: sensitivity {outcomes[flagged].sum() / outcomes.sum():.2f}, "
              f"specificity {((~flagged) & (outcomes == 0)).sum() / (outcomes == 0).sum():.2f}")


def export_outcomes(exam1: pd.DataFrame, kaggle: pd.DataFrame, path: str) -> None:
    """The Kaggle file, row for row, with the participant id and the outcomes rebuilt from event dates."""
    same_rows = len(exam1) == len(kaggle) and np.array_equal(exam1["age"].to_numpy(), kaggle["age"].to_numpy()) \
        and np.array_equal(exam1["sys_bp"].to_numpy(), kaggle["sysBP"].to_numpy())
    if not same_rows:
        raise SystemExit("The Kaggle file is not row-for-row the exam-1 cohort; not exporting.")
    out = kaggle.rename(columns={"TenYearCHD": "TenYearCHD_kaggle"})
    out.insert(0, "RANDID", exam1["RANDID"].to_numpy())
    # Blank for people who had already had a stroke: they are not at risk of a *first* CVD event,
    # and dataset.py drops rows with a blank target, so they leave the CVD model automatically.
    out["TenYearCVD"] = exam1["cvd_10y"].where(exam1["prevalent_stroke"] == 0).astype("Int64").array
    out["TenYearAnyCHD"] = exam1["any_chd_10y"].to_numpy()
    out["TenYearHardCHD"] = exam1["hard_chd_10y"].to_numpy()
    out["DiedWithin10y"] = outcome(exam1, "DEATH", "TIMEDTH").to_numpy()
    out.to_csv(path, index=False)
    print(f"\nWrote {path}: {len(out):,} rows, outcome columns "
          f"{', '.join(c for c in out.columns if c.startswith(('TenYear', 'Died')))}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--teaching", required=True)
    parser.add_argument("--kaggle", required=True)
    parser.add_argument("--export", help="write the Kaggle rows with corrected outcome columns to this CSV")
    args = parser.parse_args()

    data = load_teaching(args.teaching)
    print(f"Teaching dataset: {len(data):,} exam records, {data.RANDID.nunique():,} participants\n")

    # ---- 1. Where the Kaggle label comes from -------------------------------------------------
    exam1 = data[(data.PERIOD == 1) & (data.PREVCHD == 0)].copy()
    kaggle = pd.read_csv(args.kaggle, na_values=["NA", ""])
    exam1["kaggle_label"] = (exam1.TIMECHD <= 3650).astype(int)  # follow-up for CHD ended within 10 years
    exam1["any_chd_10y"] = outcome(exam1, "ANYCHD", "TIMECHD")
    no_event = exam1[(exam1.kaggle_label == 1) & (exam1.ANYCHD == 0)]
    print("1. Kaggle label check")
    print(f"   Exam 1 without prevalent CHD: {len(exam1):,} rows (Kaggle file: {len(kaggle):,})")
    print(f"   'CHD follow-up ended within 10 years': {int(exam1.kaggle_label.sum())} positives "
          f"(Kaggle TenYearCHD positives: {int(kaggle.TenYearCHD.sum())})")
    print(f"   ...of which a CHD event was actually recorded: {int(exam1.any_chd_10y.sum())}")
    print(f"   ...no CHD event: {len(no_event)} ({int(no_event.DEATH.sum())} died, with the death date as the end of "
          f"CHD follow-up; {int((no_event.DEATH == 0).sum())} left follow-up alive)\n")

    # ---- 2. Cohorts and outcomes ---------------------------------------------------------------
    exam1["hard_chd_10y"] = outcome(exam1, "MI_FCHD", "TIMEMIFC")
    exam1["cvd_10y"] = outcome(exam1, "CVD", "TIMECVD")  # an event dated day 0 is prevalent disease, not an outcome
    cvd1 = exam1[exam1.prevalent_stroke == 0].copy()
    cvd1["cvd_10y"] = outcome(cvd1, "CVD", "TIMECVD")
    # sensitivity analysis: drop people who died or left within 10 years without a CVD event
    cvd1_followed = cvd1[(cvd1.cvd_10y == 1) | (cvd1.TIMECVD - cvd1.TIME > TEN_YEARS)]

    exam3 = data[(data.PERIOD == 3) & (data.PREVCHD == 0) & (data.prevalent_stroke == 0) & (data.TIMECVD > data.TIME)].copy()
    exam3["cvd_10y"] = outcome(exam3, "CVD", "TIMECVD")

    pooled = data[(data.PREVCHD == 0) & (data.prevalent_stroke == 0) & (data.TIMECVD > data.TIME)].copy()
    pooled["cvd_10y"] = outcome(pooled, "CVD", "TIMECVD")

    current = FEATURE_SETS["current 13"]
    core, office = FEATURE_SETS["core 8"], FEATURE_SETS["office 8"]
    runs = [
        ("A. Exam 1 · Kaggle label (CHD or end of follow-up) · current 13 + stroke", exam1, "kaggle_label", current + ["prevalent_stroke"], False),
        ("B. Exam 1 · any CHD incl. angina · current 13 + stroke", exam1, "any_chd_10y", current + ["prevalent_stroke"], False),
        ("C. Exam 1 · hard CHD (MI or fatal CHD) · current 13 + stroke", exam1, "hard_chd_10y", current + ["prevalent_stroke"], False),
        ("D. Exam 1 · CVD (MI, fatal CHD, stroke) · current 13", cvd1, "cvd_10y", current, False),
        ("E. Exam 1 · CVD · core 8", cvd1, "cvd_10y", core, False),
        ("F. Exam 1 · CVD · office 8 (no glucose)", cvd1, "cvd_10y", office, False),
        ("G. Exam 1 · CVD · office 8 · only people followed 10 years", cvd1_followed, "cvd_10y", office, False),
        ("H. Exam 3 · CVD · office 8", exam3.dropna(subset=["hdl"]), "cvd_10y", office, False),
        ("I. Exam 3 · CVD · office 8 + HDL", exam3, "cvd_10y", office + ["hdl"], False),
        ("J. Exams 1-3 pooled · CVD · office 8 (grouped by participant)", pooled, "cvd_10y", office, True),
        ("K. Exams 1-3 pooled · CVD · current 13 (grouped by participant)", pooled, "cvd_10y", current, True),
    ]
    print("2. Repeated 5x5 cross-validation, logistic regression, complete rows only")
    results = pd.DataFrame([evaluate(*run) for run in runs])
    with pd.option_context("display.width", 260, "display.max_colwidth", 100):
        print(results.to_string(index=False))

    # ---- 3. The service's own split, old label against the corrected ones ----------------------
    print("\n3. The service's own check: 80/20 split, random_state=42, complete rows, bands at 10% and 20%")
    inputs = current + ["prevalent_stroke"]
    fixed_split_check("Kaggle label", exam1, "kaggle_label", inputs)
    fixed_split_check("Any CHD within 10 years", exam1, "any_chd_10y", inputs)
    # People with a previous stroke already have CVD, so they are left out and the stroke input is dropped.
    fixed_split_check("CVD within 10 years (no previous stroke, 13 inputs)", cvd1, "cvd_10y", current)

    if args.export:
        export_outcomes(exam1.reset_index(drop=True), kaggle, args.export)


if __name__ == "__main__":
    main()
