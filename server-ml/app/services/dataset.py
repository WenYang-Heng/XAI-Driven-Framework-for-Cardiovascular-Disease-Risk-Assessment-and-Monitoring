from functools import lru_cache
from pathlib import Path

import pandas as pd

from app.schemas import DatasetSummary


DATASET_NAME = "Framingham Heart Study"
# framingham.csv with the outcome rebuilt from the event dates in the NHLBI teaching dataset
# (scripts/teaching_dataset_experiment.py --export). The original TenYearCHD column is 1 whenever
# follow-up for CHD ended within 10 years, which counts 265 people who died or left without a CHD event.
DATASET_PATH = Path(__file__).resolve().parents[1] / "resources" / "framingham_cvd.csv"
# First cardiovascular event (MI, fatal CHD or stroke) within 10 years of the exam.
TARGET_COLUMN = "ten_year_cvd"

# Source CSV column -> API feature name. `education` is intentionally excluded:
# it is not a clinical risk factor and should not be collected by a clinical tool.
SOURCE_COLUMN_MAP = {
    "male": "sex",
    "age": "age",
    "currentSmoker": "current_smoker",
    "cigsPerDay": "cigs_per_day",
    "BPMeds": "bp_meds",
    "prevalentStroke": "prevalent_stroke",
    "prevalentHyp": "prevalent_hyp",
    "diabetes": "diabetes",
    "totChol": "tot_chol",
    "sysBP": "sys_bp",
    "diaBP": "dia_bp",
    "BMI": "bmi",
    "heartRate": "heart_rate",
    "glucose": "glucose",
    "TenYearCVD": TARGET_COLUMN,
}
FEATURE_COLUMNS = [
    "sex",
    "age",
    "current_smoker",
    "cigs_per_day",
    "bp_meds",
    "prevalent_stroke",
    "prevalent_hyp",
    "diabetes",
    "tot_chol",
    "sys_bp",
    "dia_bp",
    "bmi",
    "heart_rate",
    "glucose",
]


@lru_cache(maxsize=1)
def _load_raw_data() -> pd.DataFrame:
    """The CSV with API column names, before any rows are removed."""
    if not DATASET_PATH.exists():
        raise RuntimeError(f"Framingham dataset not found at {DATASET_PATH}.")

    raw = pd.read_csv(DATASET_PATH, na_values=["NA", ""])
    missing_columns = [column for column in SOURCE_COLUMN_MAP if column not in raw.columns]
    if missing_columns:
        missing = ", ".join(missing_columns)
        raise ValueError(f"Framingham dataset is missing required columns: {missing}")

    return raw[list(SOURCE_COLUMN_MAP)].rename(columns=SOURCE_COLUMN_MAP)


@lru_cache(maxsize=1)
def load_heart_disease_data() -> tuple[pd.DataFrame, pd.Series]:
    # Rows with any missing value are dropped, so every model trains and is tested on the same
    # complete records and nothing is filled in with guessed values. The outcome is blank for the
    # 25 people who had already had a stroke (they are not at risk of a *first* event), so they are
    # dropped here too: 4,240 -> 3,730 rows.
    data = _load_raw_data().dropna(subset=[*FEATURE_COLUMNS, TARGET_COLUMN])

    X = data[FEATURE_COLUMNS].astype(float).reset_index(drop=True)
    y = data[TARGET_COLUMN].astype(int).reset_index(drop=True)
    return X, y


def get_dataset_summary() -> DatasetSummary:
    X, y = load_heart_disease_data()
    raw = _load_raw_data()
    return DatasetSummary(
        dataset_name=DATASET_NAME,
        input_features=FEATURE_COLUMNS,
        target=TARGET_COLUMN,
        rows=len(y),
        positive_rate=round(float(y.mean()), 4),
        # Missing values in the original file, i.e. why rows were dropped.
        missing_values={
            column: int(count) for column, count in raw[FEATURE_COLUMNS].isna().sum().items() if count
        },
    )
