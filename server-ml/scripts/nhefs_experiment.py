"""Experiment: does an NHEFS cohort reach 0.70 sensitivity and 0.60 specificity at a 20% cut-off?

NHEFS followed adults who were examined in the US national survey NHANES I (1971-75) with interviews,
hospital records and death certificates until 1992. Both are public CDC files, for statistical use only.
Smoking and diabetes were recorded for 6,913 people aged 25 to 74, so only they can be used.
Blood glucose was not measured, which leaves 12 of the service's 14 inputs (nobody here has had a stroke).
The only glucose test was a urine strip, which mostly shows sugar well above normal. Part 7 adds it.

Usage (from server-ml/; docs/CVD_Dataset_Options.md lists the files):
    python scripts/nhefs_experiment.py --folder data/raw/nhefs

Nothing here touches the running service: models are trained in memory and never saved.
Every choice between cohorts is made on the training people; the held-out people are only used to
report on the choices already made. Survey weights are not used.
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

from app.services import framingham_reference, risk_model
from scripts.charls_experiment import (
    CUTOFF, MODELS, TARGET_SENSITIVITY, TARGET_SPECIFICITY, report_row, score_at_cutoff,
)

WAVES = ("82", "86", "87", "92")
DIAGNOSES = [f"diagnosis_{number}" for number in range(1, 11)]

# File and the first and last position of each column, from the CDC layouts (vitl.inputs.labels.txt, DU*.sas).
FILES = {
    "follow_up": ("nhefs/n92vitl.txt", {
        "id": (12, 16), "exam_month": (33, 34), "exam_day": (35, 36), "exam_year": (37, 38), "age": (39, 40),
        "sex": (46, 46), "cause": (53, 56), "death_month": (61, 62), "death_day": (63, 64), "death_year": (65, 66),
        "month_82": (109, 110), "day_82": (111, 112), "year_82": (113, 114),
        "month_86": (135, 136), "day_86": (137, 138), "year_86": (139, 140),
        "month_87": (166, 167), "day_87": (168, 169), "year_87": (170, 171),
        "month_92": (197, 198), "day_92": (199, 200), "year_92": (201, 202),
    }),
    "history": ("nhanes1/DU4081.txt", {
        "id": (1, 5), "heart_failure": (284, 284), "heart_attack": (287, 287), "high_bp": (290, 290),
        "stroke": (293, 293), "bp_medicine": (423, 423), "kidney_disease": (347, 347), "water_pills": (426, 426),
        "usual_activity": (445, 445), "exercise": (446, 446),
    }),
    "supplement": ("nhanes1/DU4091.txt", {
        "id": (1, 5), "ever_smoked": (378, 378), "smokes_now": (379, 379), "cigarettes": (380, 381),
        "diabetes": (487, 487), "told_high_bp": (548, 548), "told_hypertension": (549, 549),
        "takes_bp_medicine": (560, 560), "breathless": (471, 471), "chest_pain": (473, 473),
        "chest_pressure": (474, 474), "severe_chest_pain": (475, 475), "leg_pain": (476, 476),
        "speech_trouble": (482, 482), "weakness": (483, 483),
    }),
    "exam": ("nhanes1/DU4233.txt", {"id": (1, 5), "pulse": (225, 227), "systolic": (228, 230), "diastolic": (231, 233)}),
    "blood": ("nhanes1/DU4800.txt", {"id": (1, 5), "cholesterol": (237, 240), "cholesterol_note": (241, 241), "urine_glucose": (502, 502)}),
    "body": ("nhanes1/DU4111.txt", {"id": (1, 5), "kilograms": (260, 264), "centimetres": (266, 269)}),
}
STAY_COLUMNS = {
    "id": (1, 5), "month": (210, 211), "day": (212, 213), "year": (214, 215),
    **{name: (240 + 11 * index, 245 + 11 * index) for index, name in enumerate(DIAGNOSES)},
}
STAY_FILES = [(f"nhefs/n{wave}hcfs.txt", STAY_COLUMNS) for wave in WAVES]

INPUTS = [name for name in risk_model.FEATURE_COLUMNS if name not in ("prevalent_stroke", "glucose")]

# Yes/no questions the app does not ask, used only in part 6.
HABITS = ["past_smoker", "little_exercise", "inactive"]
SYMPTOMS = ["breathless", "chest_discomfort", "severe_chest_pain", "leg_pain", "speech_or_weakness", "kidney_disease", "water_pills"]
INPUT_SETS = {"current inputs": INPUTS, "habits": INPUTS + HABITS, "habits and symptoms": INPUTS + HABITS + SYMPTOMS}

# Part 7. Survey code -> 0 none, 1 trace, 2 light, 3 medium, 4 dark, 5 very dark (codebook of tape 4800).
URINE_GLUCOSE = {"0": 0, "5": 1, "1": 2, "2": 3, "3": 4, "4": 5}
URINE_INPUT_SETS = {f"{label} + urine glucose": [*inputs, "urine_glucose"] for label, inputs in INPUT_SETS.items()}

# ICD-9 codes: diagnoses in a hospital or nursing home, and underlying causes of death.
_STROKE = ("430", "431", "432", "433", "434", "436")
_CORONARY = ("410", "411", "412", "413", "414")
_GENERAL = (*_CORONARY, "4292", "428", *_STROKE, "435", "437", "438", "4402", "4439")
OUTCOMES = {
    "service": (("410", *_STROKE), (*_CORONARY, *_STROKE, "437", "438")),  # MI, coronary death or stroke
    "with_angina": ((*_CORONARY, *_STROKE), (*_CORONARY, *_STROKE, "437", "438")),
    "general_cvd": (_GENERAL, _GENERAL),  # also heart failure, TIA and leg artery disease
}
SEARCH_YEARS = (10, 12, 15, 17)
SEARCH_AGES = (25, 35, 45, 55)
TEN_YEAR_AGES = (30, 40, 45, 50)  # part 5, added after part 3 showed 10 years at 45+ just missing
EXTRA_AGES, EXTRA_MODELS = (40, 45, 50), ("logistic_regression", "random_forest")  # parts 6 and 7
REPEATS = 5  # parts 6 and 7: a choice must meet both targets in every repeat of the cross-validation
PUBLISHED_SCORE_AGES = (30, 74)  # the ages the 2008 score was made for


def read_fixed(path: str | Path, columns: dict[str, tuple[int, int]]) -> pd.DataFrame:
    """Columns of text cut from the given first and last positions, blanks kept."""
    lines = pd.Series(Path(path).read_text(encoding="latin-1").splitlines())
    return pd.DataFrame({name: lines.str.slice(start - 1, end) for name, (start, end) in columns.items()})


def load(folder: str | Path) -> dict[str, pd.DataFrame]:
    folder = Path(folder)
    tables = {name: read_fixed(folder / file, columns) for name, (file, columns) in FILES.items()}
    tables["stays"] = pd.concat([read_fixed(folder / file, columns) for file, columns in STAY_FILES], ignore_index=True)
    return tables


def _number(text: pd.Series, low: float, high: float) -> pd.Series:
    """Missing when blank or outside the range, which also removes codes such as 888 and 9999."""
    values = pd.to_numeric(text.str.strip(), errors="coerce")
    return values.where(values.between(low, high))


def _date(table: pd.DataFrame, month: str, day: str, year: str) -> pd.Series:
    """The date as a decimal year; an unknown month becomes mid-year. Years 98 and 99 mean 'no date'."""
    return (
        1900 + _number(table[year], 68, 93)
        + (_number(table[month], 1, 12).fillna(6.5) - 1) / 12
        + (_number(table[day], 1, 31).fillna(15) - 1) / 366
    )


def first_event_years(tables: dict[str, pd.DataFrame], people: pd.DataFrame, outcome: str) -> pd.Series:
    """Years from the examination to each person's first event of this kind; missing if none is known."""
    stay_codes, death_codes = OUTCOMES[outcome]
    stays = tables["stays"]
    # Diagnoses start in the second character; a P in the first means only 'possible'.
    has_event = pd.concat(
        [stays[name].str[1:].str.startswith(stay_codes) & (stays[name].str[:1] != "P") for name in DIAGNOSES], axis=1
    ).any(axis=1)
    stay_dates = _date(stays, "month", "day", "year")[has_event].groupby(stays["id"]).min()
    dates = pd.concat([
        people["id"].map(stay_dates),
        people["death_date"].where(people["cause"].str.startswith(death_codes)),
    ], axis=1).min(axis=1)
    return dates - people["exam_date"]


def build_people(tables: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, dict[str, int]]:
    """One row per usable person (inputs at the examination, follow-up dates), and the number left at each step."""
    people = tables["supplement"].copy()
    for name in ("follow_up", "history", "exam", "blood", "body"):
        people = people.merge(tables[name], on="id", how="inner", validate="one_to_one")
    counts = {"smoking and diabetes recorded": len(people)}

    people["exam_date"] = _date(people, "exam_month", "exam_day", "exam_year")
    people["death_date"] = _date(people, "death_month", "death_day", "death_year")
    interviews = [_date(people, f"month_{wave}", f"day_{wave}", f"year_{wave}") for wave in WAVES]
    people["last_interview"] = pd.concat(interviews, axis=1).max(axis=1)

    # 2 is "never had it". Some people who had it were left blank, so only a 2 counts as no.
    never = (people[["heart_attack", "stroke", "heart_failure"]] == "2").all(axis=1)
    before = first_event_years(tables, people, "general_cvd") < 0
    people = people[never & ~before]
    counts["no earlier CVD"] = len(people)

    smokes = people["smokes_now"] == "1"
    known = (people["ever_smoked"] == "2") | people["smokes_now"].isin(["1", "2"])
    high_bp = people["high_bp"].isin(["1", "3", "9"]) | (people["told_high_bp"] == "1") | (people["told_hypertension"] == "1")
    height = _number(people["centimetres"], 1000, 2300) / 1000
    inputs = pd.DataFrame({
        "sex": people["sex"].map({"1": 1, "2": 0}),
        "age": _number(people["age"], 25, 77),
        "current_smoker": smokes.where(known).astype(float),
        "cigs_per_day": _number(people["cigarettes"], 0, 80).where(smokes, 0).where(known),
        "bp_meds": people["bp_medicine"].isin(["1", "2"]) | (people["takes_bp_medicine"] == "1"),
        "prevalent_hyp": high_bp,
        "diabetes": people["diabetes"] == "1",
        "tot_chol": _number(people["cholesterol"], 40, 1500).where(people["cholesterol_note"] == "0"),
        "sys_bp": _number(people["systolic"], 60, 300),
        "dia_bp": _number(people["diastolic"], 20, 200),
        "bmi": _number(people["kilograms"], 2500, 25000) / 100 / height**2,
        "heart_rate": _number(people["pulse"], 30, 220),
        "past_smoker": (people["ever_smoked"] == "1") & (people["smokes_now"] == "2"),
        "little_exercise": people["exercise"] == "3",
        "inactive": people["usual_activity"] == "3",
        "breathless": people["breathless"] == "1",
        "chest_discomfort": (people["chest_pain"] == "1") | (people["chest_pressure"] == "1"),
        "severe_chest_pain": people["severe_chest_pain"] == "1",
        "leg_pain": people["leg_pain"] == "1",
        "speech_or_weakness": (people["speech_trouble"] == "1") | (people["weakness"] == "1"),
        "kidney_disease": people["kidney_disease"].isin(["1", "3", "9"]),
        "water_pills": people["water_pills"].isin(["1", "2"]),
        "urine_glucose": people["urine_glucose"].map(URINE_GLUCOSE),
    }).astype(float)
    kept = people[["id", "cause", "exam_date", "death_date", "last_interview"]]
    people = pd.concat([kept, inputs[INPUTS + HABITS + SYMPTOMS + ["urine_glucose"]]], axis=1).dropna(subset=INPUTS).reset_index(drop=True)
    counts["all 12 inputs recorded"] = len(people)
    return people, counts


def outcome_within(people: pd.DataFrame, event_years: pd.Series, years: float) -> pd.Series:
    """1 for an event in time; 0 when an interview, a later event or a death from another cause shows
    there was none; missing for people who were not followed long enough."""
    died = people["death_date"] - people["exam_date"]
    followed = (people["last_interview"] - people["exam_date"] >= years) | (event_years > years) | (died >= years)
    other_death = (died < years) & ~people["cause"].str.strip().isin(["", "0000"])
    outcome = pd.Series(np.nan, index=people.index)
    outcome[followed | other_death] = 0
    outcome[event_years <= years] = 1
    return outcome


def _fit_and_predict(name: str, train: pd.DataFrame, other: pd.DataFrame, inputs: list[str] = INPUTS) -> np.ndarray:
    return risk_model._build_model(name).fit(train[inputs], train["cvd"]).predict_proba(other[inputs])[:, 1]


def _cross_validated(name: str, people: pd.DataFrame, inputs: list[str] = INPUTS, seed: int = 42) -> np.ndarray:
    risks = np.empty(len(people))
    for fit_rows, check_rows in StratifiedKFold(5, shuffle=True, random_state=seed).split(people, people["cvd"]):
        risks[check_rows] = _fit_and_predict(name, people.iloc[fit_rows], people.iloc[check_rows], inputs)
    return risks


def _repeated(label: str, name: str, people: pd.DataFrame, inputs: list[str], repeats: int) -> dict:
    """Averages over several random cross-validations, and how many of them met both targets."""
    outcomes = people["cvd"].to_numpy()
    results = [score_at_cutoff(outcomes, _cross_validated(name, people, inputs, seed)) for seed in range(repeats)]
    averages = {key: np.mean([result[key] for result in results]) for key in ("auc", "sensitivity", "specificity")}
    return {"model": label, **{key: f"{value:.3f}" for key, value in averages.items()},
            "met both": sum(result["meets_target"] for result in results)}


def _cohort(people: pd.DataFrame, events: pd.Series, years: float, minimum_age: int = 25) -> pd.DataFrame:
    cohort = people.assign(cvd=outcome_within(people, events, years))
    return cohort[cohort["cvd"].notna() & (cohort["age"] >= minimum_age)].reset_index(drop=True)


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folder", required=True, help="folder holding nhefs/ and nhanes1/")
    args = parser.parse_args(arguments)

    tables = load(args.folder)
    people, counts = build_people(tables)
    print("NHEFS, adults examined in 1971-75 and followed to 1992")
    for step, number in counts.items():
        print(f"   {number:>6,}  {step}")

    events = pd.DataFrame({outcome: first_event_years(tables, people, outcome) for outcome in OUTCOMES})
    train_ids, _ = train_test_split(people["id"], test_size=0.2, random_state=42, stratify=events["general_cvd"].notna())
    in_training = people["id"].isin(train_ids)

    def split(outcome: str, years: float, minimum_age: int = 25) -> tuple[pd.DataFrame, pd.DataFrame]:
        return tuple(_cohort(people[rows], events.loc[rows, outcome], years, minimum_age) for rows in (in_training, ~in_training))

    everyone = _cohort(people, events["service"], 10)
    print(f"   {len(everyone):>6,}  followed for 10 years")
    print(f"   {int(everyone['cvd'].sum()):>6,}  had a heart attack, coronary death or stroke in that time ({everyone['cvd'].mean():.1%})")

    target = f"target: sensitivity {TARGET_SENSITIVITY:.2f}, specificity {TARGET_SPECIFICITY:.2f}"
    train, test = split("service", 10)
    print(f"\n1. The service's own outcome within 10 years, {CUTOFF:.0%} cut-off ({target})")
    validated = [report_row(name, train["cvd"].to_numpy(), _cross_validated(name, train), False) for name in MODELS]
    print(f"   Cross-validation on {len(train):,} training people\n{pd.DataFrame(validated).to_string(index=False)}")
    tested = [report_row(name, test["cvd"].to_numpy(), _fit_and_predict(name, train, test), True) for name in MODELS]
    print(f"   {len(test):,} held-out people (95% intervals in brackets)\n{pd.DataFrame(tested).to_string(index=False)}")

    print("\n2. The current Framingham models, unchanged, on everyone (glucose is missing, so they fill it in)")
    unchanged = []
    for name in MODELS:
        saved = risk_model._load_model_artifact(name)
        if saved is not None:
            rows = everyone.assign(prevalent_stroke=0.0, glucose=np.nan)[risk_model.FEATURE_COLUMNS]
            unchanged.append(report_row(name, everyone["cvd"].to_numpy(), saved.predict_proba(rows)[:, 1], True))
    print(pd.DataFrame(unchanged).to_string(index=False) if unchanged else "   No saved models found; skipped.")

    print("\n3. Other outcomes, follow-up times and ages: logistic regression, cross-validated on training people only")
    searched, passed = [], []
    for outcome in OUTCOMES:
        for years in SEARCH_YEARS:
            for minimum_age in SEARCH_AGES:
                train, _ = split(outcome, years, minimum_age)
                result = score_at_cutoff(train["cvd"].to_numpy(), _cross_validated(MODELS[0], train))
                searched.append({
                    "outcome": outcome, "years": years, "ages": f"{minimum_age}+", "people": len(train),
                    "observed": f"{result['observed']:.1%}", "AUC": f"{result['auc']:.3f}",
                    "sensitivity": f"{result['sensitivity']:.3f}", "specificity": f"{result['specificity']:.3f}",
                    "meets both": "yes" if result["meets_target"] else "no",
                })
                if result["meets_target"]:
                    passed.append((outcome, years, minimum_age))
    print(pd.DataFrame(searched).to_string(index=False))

    print(f"\n4. The {len(passed)} that met both targets, on the held-out people")
    confirmed = []
    for choice in passed:
        train, test = split(*choice)
        label = f"{choice[0]}, {choice[1]} years, {choice[2]}+"
        confirmed.append(report_row(label, test["cvd"].to_numpy(), _fit_and_predict(MODELS[0], train, test), True))
    print(pd.DataFrame(confirmed).to_string(index=False) if confirmed else "   None did.")

    print("\n5. Any CVD within 10 years, the outcome the 2008 Framingham score and its 20% line were made for")
    everyone = _cohort(people, events["general_cvd"], 10)
    everyone = everyone[everyone["age"].between(*PUBLISHED_SCORE_AGES)]
    published = framingham_reference.general_cvd_risk(everyone)
    row = report_row("published score", everyone["cvd"].to_numpy(), published, True)
    print(f"   The published Framingham score, not trained here, on {len(everyone):,} people aged 30 to 74")
    print(pd.DataFrame([row]).to_string(index=False))

    print("   New models, cross-validated on training people only")
    searched, passed = [], []
    for minimum_age in TEN_YEAR_AGES:
        train, _ = split("general_cvd", 10, minimum_age)
        for name in MODELS:
            row = report_row(f"{name}, {minimum_age}+", train["cvd"].to_numpy(), _cross_validated(name, train), False)
            searched.append(row)
            if row["meets both"] == "yes":
                passed.append((name, minimum_age))
    print(pd.DataFrame(searched).to_string(index=False))
    print(f"   The {len(passed)} that met both targets, on the held-out people")
    confirmed = []
    for name, minimum_age in passed:
        train, test = split("general_cvd", 10, minimum_age)
        confirmed.append(report_row(f"{name}, {minimum_age}+", test["cvd"].to_numpy(), _fit_and_predict(name, train, test), True))
    print(pd.DataFrame(confirmed).to_string(index=False) if confirmed else "   None did.")

    def report_input_sets(input_sets: dict[str, list[str]]) -> None:
        """Compares ages, inputs and models on training people; only those that always pass see the held-out people."""
        choices = {
            f"{name}, {minimum_age}+, {label}": (name, minimum_age, inputs)
            for minimum_age in EXTRA_AGES for label, inputs in input_sets.items() for name in EXTRA_MODELS
        }
        searched = Parallel(n_jobs=4)(
            delayed(_repeated)(label, name, split("general_cvd", 10, minimum_age)[0], inputs, REPEATS)
            for label, (name, minimum_age, inputs) in choices.items()
        )
        print(pd.DataFrame(searched).to_string(index=False))
        passed = [row["model"] for row in searched if row["met both"] == REPEATS]
        print(f"   The {len(passed)} that met both targets every time, on the held-out people")
        confirmed = []
        for label in passed:
            name, minimum_age, inputs = choices[label]
            train, test = split("general_cvd", 10, minimum_age)
            risks = _fit_and_predict(name, train, test, inputs)
            confirmed.append(report_row(label, test["cvd"].to_numpy(), risks, True))
        print(pd.DataFrame(confirmed).to_string(index=False) if confirmed else "   None did.")

    print(f"\n6. The same 10-year outcome with extra questions, {REPEATS} cross-validations on training people only")
    report_input_sets(INPUT_SETS)

    print(f"\n7. The same with the urine glucose test, {REPEATS} cross-validations on training people only")
    print("   This is not blood sugar. The held-out people were already used in part 6, so this is not a fresh check.")
    report_input_sets(URINE_INPUT_SETS)


if __name__ == "__main__":
    main()
