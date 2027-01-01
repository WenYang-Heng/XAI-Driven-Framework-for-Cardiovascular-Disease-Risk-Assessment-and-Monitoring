"""The clinician inputs, shared by predictions and clinician workflows, and which of them each model reads."""

from datetime import date, datetime
from typing import Any


# How the saved inputs are named. The Tehran model reads the same names, so it did not need a new set.
FEATURE_SET = "framingham"

FEATURE_COLUMNS = [
    "sex",
    "age",
    "current_smoker",
    "cigs_per_day",
    "bp_meds",
    "prevalent_stroke",
    "prevalent_chd",
    "prevalent_hyp",
    "diabetes",
    "tot_chol",
    "hdl",
    "sys_bp",
    "dia_bp",
    "bmi",
    "heart_rate",
    "glucose",
]

# What the four Framingham models read. Assessments saved before the Tehran model became the default have exactly these.
FRAMINGHAM_INPUTS = [feature for feature in FEATURE_COLUMNS if feature not in ("prevalent_chd", "hdl")]
ONLY_FRAMINGHAM = ("cigs_per_day", "prevalent_hyp", "bmi", "heart_rate")

TEHRAN_MODEL = "tehran_network"
# As in server-ml's tehran_network.json. "earlier_disease" is a previous stroke or earlier heart disease.
TEHRAN_INPUTS = [
    "sex", "age", "current_smoker", "bp_meds", "diabetes", "tot_chol", "hdl", "sys_bp", "glucose", "earlier_disease",
]

# Stable patient history, stored on patient_cases. `age` is derived from date_of_birth.
HISTORY_FIELDS = [
    "sex",
    "current_smoker",
    "cigs_per_day",
    "bp_meds",
    "prevalent_stroke",
    "prevalent_chd",
    "prevalent_hyp",
    "diabetes",
]

# Per-visit readings, stored on patient_measurements.
VITAL_FIELDS = ["sys_bp", "dia_bp", "heart_rate", "bmi"]
LAB_FIELDS = ["tot_chol", "hdl", "glucose"]
MEASUREMENT_FIELDS = VITAL_FIELDS + LAB_FIELDS

# Readings older than this are flagged as stale when pre-filling an assessment.
STALE_AFTER_DAYS = {**{field: 90 for field in VITAL_FIELDS}, **{field: 365 for field in LAB_FIELDS}}


BINARY_FIELDS = {"sex", "current_smoker", "bp_meds", "prevalent_stroke", "prevalent_chd", "prevalent_hyp", "diabetes"}

# Inclusive numeric ranges; must match server-ml's RiskPredictionRequest.
FEATURE_RANGES: dict[str, tuple[float, float]] = {
    "age": (18, 100),
    "cigs_per_day": (0, 100),
    "tot_chol": (80, 700),
    "hdl": (10, 200),
    "sys_bp": (70, 300),
    "dia_bp": (40, 160),
    "bmi": (12, 70),
    "heart_rate": (30, 200),
    "glucose": (40, 500),
}

FEATURE_LABELS = {
    "sex": "Sex",
    "age": "Age",
    "current_smoker": "Current Smoker",
    "cigs_per_day": "Cigarettes per Day",
    "bp_meds": "On BP Medication",
    "prevalent_stroke": "Previous Stroke",
    "prevalent_chd": "Earlier Heart Disease",
    "prevalent_hyp": "Hypertension",
    "diabetes": "Diabetes",
    "tot_chol": "Total Cholesterol",
    "hdl": "HDL Cholesterol",
    "sys_bp": "Systolic BP",
    "dia_bp": "Diastolic BP",
    "bmi": "BMI",
    "heart_rate": "Resting Heart Rate",
    "glucose": "Glucose",
    "earlier_disease": "Earlier Heart Disease or Stroke",
}

# Training-set means, used as the drift baseline in admin monitoring.
TRAINING_MEANS = {
    "sys_bp": 132.4,
    "dia_bp": 82.9,
    "tot_chol": 236.7,
    "heart_rate": 75.9,
    "bmi": 25.8,
    "glucose": 82.0,
    "cigs_per_day": 9.0,
}


def model_inputs(model_name: str) -> list[str]:
    return TEHRAN_INPUTS if model_name == TEHRAN_MODEL else FRAMINGHAM_INPUTS


def required_inputs(model_name: str) -> list[str]:
    """What an assessment asks for, sends and saves: the inputs its model reads, and the two that only the warning rules
    may need (diastolic pressure and earlier heart disease)."""
    if model_name == TEHRAN_MODEL:
        return [feature for feature in FEATURE_COLUMNS if feature not in ONLY_FRAMINGHAM]
    return [feature for feature in FEATURE_COLUMNS if feature != "hdl"]


def model_version(model_name: str) -> str:
    """Must match server-ml. "-keras" tells the Tehran weights of 2 January 2027 from the ones saved assessments used before."""
    return f"tehran-cvd10-{model_name}-keras" if model_name == TEHRAN_MODEL else f"framingham-cvd10-{model_name}"


def model_dataset(model_name: str) -> str:
    return "Tehran Lipid and Glucose Study" if model_name == TEHRAN_MODEL else "Framingham Heart Study"


def input_value(feature: str, values: dict[str, Any]) -> Any:
    """What a model read for one of its inputs."""
    if feature == "earlier_disease":
        return int(values.get("prevalent_stroke") == 1 or values.get("prevalent_chd") == 1)
    return values.get(feature)


def is_complete(saved: dict[str, Any], model_name: str) -> bool:
    """A saved assessment with everything its model reads, so it can be scored again."""
    # Framingham assessments from before the Tehran model have no "prevalent_chd".
    needed = required_inputs(model_name) if model_name == TEHRAN_MODEL else FRAMINGHAM_INPUTS
    return all(saved.get(feature) is not None for feature in needed)


def validate_features(values: dict[str, Any], model_name: str) -> list[str]:
    """Return human-readable errors for missing or out-of-range inputs. Values the model does not need are ignored."""
    required = required_inputs(model_name)
    missing = [feature for feature in required if values.get(feature) in (None, "")]
    if missing:
        return [f"Missing required fields: {', '.join(missing)}"]

    errors = []
    for feature in required:
        try:
            number = float(values[feature])
        except (TypeError, ValueError):
            errors.append(f"Invalid value for {feature}.")
            continue

        if feature in BINARY_FIELDS:
            if number not in (0, 1):
                errors.append(f"{feature} must be 0 or 1.")
            continue

        low, high = FEATURE_RANGES[feature]
        if not low <= number <= high:
            errors.append(f"{feature} must be between {low:g} and {high:g}.")

    if not errors and "cigs_per_day" in required and float(values["current_smoker"]) == 0 and float(values["cigs_per_day"]) > 0:
        errors.append("cigs_per_day must be 0 when current_smoker is 0.")
    if not errors and "hdl" in required and float(values["hdl"]) >= float(values["tot_chol"]):
        errors.append("hdl must be lower than tot_chol, which includes it.")
    return errors


def coerce_features(values: dict[str, Any], model_name: str) -> dict[str, float | int]:
    """The model's own inputs, as the numeric types server-ml expects. An older saved assessment may lack one."""
    return {
        feature: int(float(values[feature])) if feature in BINARY_FIELDS or feature == "age" else float(values[feature])
        for feature in required_inputs(model_name)
        if values.get(feature) is not None
    }


def age_on(date_of_birth: date | str | None, on: date | None = None) -> int | None:
    if not date_of_birth:
        return None
    born = date.fromisoformat(date_of_birth[:10]) if isinstance(date_of_birth, str) else date_of_birth
    today = on or date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def bmi_from(height_cm: float | None, weight_kg: float | None) -> float | None:
    if not height_cm or not weight_kg:
        return None
    return round(float(weight_kg) / (float(height_cm) / 100) ** 2, 1)


def days_since(value: datetime | str | None, now: datetime) -> int | None:
    if not value:
        return None
    moment = datetime.fromisoformat(value) if isinstance(value, str) else value
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=now.tzinfo)
    return (now - moment).days
