"""The app's current clinician model beside the 10-input Tehran model: made-up patients, one change at a time, and real people.

    .venv/bin/python scripts/compare_test_cases.py --study data/raw/tlgs/pone.0167623.s003.dta \\
        --with-earlier-disease data/raw/tlgs/pone.0167623.s002.dta

Current model: logistic regression with 14 inputs, trained on Framingham.
Tehran model: a small network whose inputs can only act in their known direction, trained on the Tehran study (adults 30+ with
high blood pressure, raised blood sugar or earlier heart disease). It is only meant for that group.

    1. Made-up patients. They show how the models differ, not which one is right. They were written before any was scored.
    2. One made-up man, changing one thing at a time.
    3. Real people neither model was trained on, from both studies. Totals only.
    4. Where the Tehran model is weak: made-up patients picked to probe it, then every Tehran adult aged 30+, in its group or not,
       50 times over, each scored by a model that never saw their family.

The app does not show the model's level as it is: very high blood pressure, diabetes or a previous stroke make a patient high risk
whatever the model says (server-api, services/clinical_safety.py). Both models are shown with those rules, and the real people without
them too. The current model cannot react to a previous stroke by itself: nobody in its data had one.

Read with care: the two percentages do not mean the same thing. The app's is a first heart attack, coronary death or stroke within
10 years. Tehran's also counts unstable angina and coronary disease found on an angiogram, so it should be somewhat higher.
Tehran does not record cigarettes per day, so its smokers are given the app's median, and it does not separate earlier heart disease
from earlier stroke, so the app is told "no stroke". Nothing is saved and the running service is not touched.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.model_selection import StratifiedGroupKFold, train_test_split

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.services import risk_model
from app.services.framingham_dataset import INPUT_COLUMNS
from scripts import market_calculator as market
from scripts import tlgs_everyone as everyone
from scripts import tlgs_risk_model as tehran
from scripts.charls_experiment import score_at_cutoff
from scripts.framingham_market_match import build_exam
from scripts.same_inputs import MG_DL_PER_MMOL_L, website_risk
from scripts.teaching_dataset_experiment import load_teaching

CURRENT_MODEL = "logistic_regression"
INPUTS = ["sex", "age", "current_smoker", "bp_meds", "diabetes", "tot_chol", "hdl", "sys_bp", "glucose", "earlier_disease"]
HIDDEN = 4
GLUCOSE_MG_PER_MMOL = 18.016
VERY_HIGH_SYSTOLIC, VERY_HIGH_DIASTOLIC = 180, 110
tehran.DIRECTIONS["earlier_disease"] = 1  # can only raise the risk

FIELDS = ("sex", "age", "smoker", "cigs", "meds", "diabetes", "chol", "hdl", "sys", "dia", "bmi", "heart_rate", "glucose", "earlier", "stroke")
# Cholesterol, HDL and glucose are in mmol/L.
CASES = {
    "Healthy woman, 35":                          (0, 35, 0, 0, 0, 0, 4.8, 1.5, 112, 72, 22, 70, 4.9, 0, 0),
    "Healthy man, 45":                            (1, 45, 0, 0, 0, 0, 5.0, 1.2, 122, 78, 24, 70, 5.0, 0, 0),
    "Man 50, smoker, normal pressure and sugar":  (1, 50, 1, 20, 0, 0, 5.8, 1.0, 124, 78, 25, 76, 5.2, 0, 0),
    "Man 45, high blood pressure":                (1, 45, 0, 0, 0, 0, 5.4, 1.1, 146, 92, 26, 74, 5.2, 0, 0),
    "The same man, smoking 20 a day":             (1, 45, 1, 20, 0, 0, 5.4, 1.1, 146, 92, 26, 74, 5.2, 0, 0),
    "Man 40, poorly controlled diabetes":         (1, 40, 0, 0, 0, 1, 5.6, 0.9, 132, 84, 29, 80, 14.0, 0, 0),
    "Woman 50, prediabetes, overweight":          (0, 50, 0, 0, 0, 0, 5.6, 1.2, 128, 82, 29, 74, 6.2, 0, 0),
    "Man 55, diabetes":                           (1, 55, 0, 0, 0, 1, 5.2, 1.0, 134, 84, 28, 76, 8.5, 0, 0),
    "Woman 58, diabetes, treated blood pressure": (0, 58, 0, 0, 1, 1, 5.4, 1.1, 142, 84, 30, 78, 9.0, 0, 0),
    "Man 60, smoker, high pressure, cholesterol": (1, 60, 1, 20, 0, 0, 6.8, 0.9, 152, 90, 27, 78, 5.4, 0, 0),
    "Woman 65, treated blood pressure only":      (0, 65, 0, 0, 1, 0, 5.2, 1.5, 136, 78, 25, 70, 5.2, 0, 0),
    "Man 68, treated blood pressure only":        (1, 68, 0, 0, 1, 0, 5.0, 1.2, 144, 80, 26, 70, 5.4, 0, 0),
    "Man 57, treated blood pressure":             (1, 57, 0, 0, 1, 0, 5.0, 1.1, 138, 84, 26, 72, 5.5, 0, 0),
    "The same man, after a stroke":               (1, 57, 0, 0, 1, 0, 5.0, 1.1, 138, 84, 26, 72, 5.5, 1, 1),
    "Man 70, smoker, diabetes, treated pressure": (1, 70, 1, 20, 1, 1, 6.0, 0.9, 160, 88, 28, 80, 10.0, 0, 0),
}
BASE = dict(zip(FIELDS, (1, 55, 0, 0, 0, 0, 5.4, 1.2, 148, 90, 26, 72, 5.2, 0, 0), strict=True))
CHANGES = {
    "smokes 20 a day": {"smoker": 1, "cigs": 20},
    "10 years older": {"age": 65},
    "a woman instead": {"sex": 0},
    "upper pressure +20": {"sys": 168},
    "lower pressure +10": {"dia": 100},
    "cholesterol +1.0 mmol/L": {"chol": 6.4},
    "HDL 1.2 to 0.8 mmol/L": {"hdl": 0.8},
    "glucose 5.2 to 6.5 mmol/L": {"glucose": 6.5},
    "diabetes, glucose 9.0 mmol/L": {"diabetes": 1, "glucose": 9.0},
    "BMI +5": {"bmi": 31},
    "heart rate +20": {"heart_rate": 92},
    "had a stroke before": {"earlier": 1, "stroke": 1},
}
NORMAL = {"sys": 122, "dia": 78}
PROBES = {  # changes from BASE, written before any was scored
    "lower pressure 82": {"dia": 82}, "lower pressure 108": {"dia": 108},
    "BMI 23": {"bmi": 23}, "BMI 40": {"bmi": 40},
    "smokes 3 a day": {"smoker": 1, "cigs": 3}, "smokes 40 a day": {"smoker": 1, "cigs": 40},
    "HDL 0.8 mmol/L": {"hdl": 0.8}, "HDL 1.8 mmol/L": {"hdl": 1.8},
    "just outside the group, 139/89": {"sys": 139, "dia": 89}, "just inside, 140/90": {"sys": 140, "dia": 90},
    "healthy man, 70": NORMAL | {"age": 70}, "healthy woman, 70": NORMAL | {"age": 70, "sex": 0},
    "man 42, heart attack before, rest normal": NORMAL | {"age": 42, "earlier": 1},
    "woman 38, smoker, 170/104": {"age": 38, "sex": 0, "smoker": 1, "cigs": 20, "sys": 170, "dia": 104},
    "man 32, smoker, diabetes": {"age": 32, "smoker": 1, "cigs": 20, "diabetes": 1, "glucose": 11.0, "sys": 128, "dia": 82},
}
REPEATS = 50


def build_people(rows: list[dict]) -> pd.DataFrame:
    """The inputs both models read. High blood pressure follows from the readings and the medicine."""
    people = pd.DataFrame(rows)[list(FIELDS)].astype(float).rename(columns={
        "smoker": "current_smoker", "cigs": "cigs_per_day", "meds": "bp_meds", "chol": "tot_chol", "sys": "sys_bp", "dia": "dia_bp",
        "earlier": "earlier_disease", "stroke": "prevalent_stroke",
    })
    people[["tot_chol", "hdl"]] *= MG_DL_PER_MMOL_L
    people["glucose"] *= GLUCOSE_MG_PER_MMOL
    high = (people["sys_bp"] >= 140) | (people["dia_bp"] >= 90) | (people["bp_meds"] == 1)
    return people.assign(prevalent_hyp=high.astype(float))


def in_tehran_group(people: pd.DataFrame) -> np.ndarray:
    return (everyone.at_risk(people) & (people["age"] >= everyone.AT_RISK_AGE)).to_numpy()


def current_risk(people: pd.DataFrame) -> np.ndarray:
    return risk_model.get_model(CURRENT_MODEL).predict_proba(people[risk_model.FEATURE_COLUMNS])[:, 1]


def high_by_rule(people: pd.DataFrame) -> np.ndarray:
    """Who the app calls high risk whatever the model says. A copy of server-api's clinical_safety.assess."""
    very_high = (people["sys_bp"] >= VERY_HIGH_SYSTOLIC) | (people["dia_bp"] >= VERY_HIGH_DIASTOLIC)
    return (very_high | (people["diabetes"] == 1) | (people["prevalent_stroke"] == 1)).to_numpy()


def shown(people: pd.DataFrame, risks: np.ndarray) -> list[str]:
    """The category a clinician sees."""
    return ["high" if rule else risk_model._risk_level(risk) for rule, risk in zip(high_by_rule(people), risks, strict=True)]


def website(people: pd.DataFrame) -> list[str]:
    risks = zip(website_risk(people), people["earlier_disease"], people["diabetes"], strict=True)
    return ["not for these" if earlier else ("> 30%" if risk >= 0.30 else f"{risk:.1%}") + (", high (diabetes)" if diabetes else "")
            for risk, earlier, diabetes in risks]


def as_the_app_reads(people: pd.DataFrame) -> pd.DataFrame:
    """Real Tehran people with the two answers the study does not have."""
    training = risk_model.get_evaluation_split()[0]
    cigarettes = training.loc[training["current_smoker"] == 1, "cigs_per_day"].median()
    return people.assign(cigs_per_day=people["current_smoker"] * cigarettes, prevalent_stroke=0.0)


def app_never_trained_on(people: pd.DataFrame, exam1: pd.DataFrame) -> pd.DataFrame:
    """Third-exam Framingham people who were not in the app's training set. The split is the app's own, repeated with their numbers."""
    rows = exam1.dropna(subset=[*INPUT_COLUMNS, "TenYearCVD"]).reset_index(drop=True)
    training, _ = train_test_split(rows, test_size=0.2, stratify=rows["TenYearCVD"].astype(int), random_state=42)
    if not np.allclose(training["age"], risk_model.get_evaluation_split()[0]["age"]):
        raise ValueError("the split does not match the one the app trained on")
    return people[~people["RANDID"].isin(training["RANDID"])].reset_index(drop=True)


def cross_checked(adults: pd.DataFrame, seed: int) -> np.ndarray:
    """Everyone's risk from a Tehran model that learned from its own group only and never saw their family."""
    tehran.DIRECTIONS["earlier_disease"] = 1  # again here, because this runs in other processes
    group, risks = everyone.at_risk(adults).to_numpy(), np.empty(len(adults))
    folds = StratifiedGroupKFold(5, shuffle=True, random_state=seed)
    for fit_rows, check_rows in folds.split(adults, adults["cvd"] + 2 * group, adults["cluster_new"]):
        fitting = adults.iloc[fit_rows][group[fit_rows]].reset_index(drop=True)
        risks[check_rows] = tehran.DirectionNetwork(INPUTS, HIDDEN).fit(fitting).risk(adults.iloc[check_rows])
    return risks


def _show_limits(adults: pd.DataFrame) -> None:
    runs = Parallel(n_jobs=-1)(delayed(cross_checked)(adults, seed) for seed in range(REPEATS))
    now, outcomes = current_risk(as_the_app_reads(adults)), adults["cvd"].to_numpy()
    group, age, men = everyone.at_risk(adults), adults["age"], adults["sex"] == 1
    parts = {"everyone 30+": age >= 30, "   outside its group": ~group, "   its group": group, "      under 50": group & (age < 50),
             "      60 and over": group & (age >= 60), "      men 60 and over": group & (age >= 60) & men}
    rows = []
    for label, part in parts.items():
        part = part.to_numpy()
        scores = [score_at_cutoff(outcomes[part], risks[part]) for risks in runs]
        current = score_at_cutoff(outcomes[part], now[part])
        rows.append({"": label, "people": part.sum(), "events": outcomes[part].sum(),
                     **{key: np.mean([score[key] for score in scores]) for key in (*everyone.SCORES, "flagged")},
                     "met both": sum(score["meets_target"] for score in scores),
                     **{f"current {key}": current[key] for key in ("auc", "sensitivity", "specificity")}})
    print(pd.DataFrame(rows).round(3).to_string(index=False))


def _show_people(people: pd.DataFrame, labels: list[str], model: tehran.DirectionNetwork) -> None:
    columns = {"patient": labels}
    for name, risks in (("current", current_risk(people)), ("Tehran", model.risk(people))):
        columns |= {name: [f"{risk:.1%}" for risk in risks], f"{name}, shown as": shown(people, risks)}
    columns |= {"MySihatPal": website(people), "in Tehran's group": np.where(in_tehran_group(people), "yes", "no")}
    print(pd.DataFrame(columns).to_string(index=False))


def _show_real(label: str, people: pd.DataFrame, model: tehran.DirectionNetwork) -> None:
    outcomes, now, new = people["cvd"].to_numpy(), current_risk(people), model.risk(people)
    print(f"\n   {label}: {len(people):,} people, {outcomes.sum()} events ({outcomes.mean():.1%})")
    rows = {"current": now, "Tehran": new}
    scores = {name: {key: score_at_cutoff(outcomes, risks)[key] for key in everyone.SCORES} for name, risks in rows.items()}
    print(pd.DataFrame(scores).T.round(3).to_string())
    print("   Tehran minus current:", market._differences(people, new, now).split(", found")[0])
    now, new = (np.where(high_by_rule(people), np.maximum(risks, 0.201), risks) for risks in (now, new))
    for name, risks in (("current", now), ("Tehran", new)):
        score = score_at_cutoff(outcomes, risks)
        print(f"   {name} with the app's rules: sensitivity {score['sensitivity']:.3f}, specificity {score['specificity']:.3f}")
    print("   Tehran minus current, both with the rules:", market._differences(people, new, now).split(", ", 1)[1].split(", found")[0])


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--study", required=True, help="S3 File of the Tehran paper (.dta)")
    parser.add_argument("--with-earlier-disease", required=True, help="S2 File of the Tehran paper (.dta)")
    parser.add_argument("--teaching", help="Framingham teaching file (.csv), for the Framingham people")
    parser.add_argument("--exam1", help="Framingham first exam with participant numbers (.csv)")
    args = parser.parse_args(arguments)

    free, full = (pd.read_stata(path, convert_categoricals=False) for path in (args.study, args.with_earlier_disease))
    held_out = everyone.held_out_families(free, full)
    adults = everyone.first_phase(full, everyone.AT_RISK_AGE)
    group = adults[everyone.at_risk(adults)]
    testing = group["cluster_new"].isin(held_out)
    model = tehran.DirectionNetwork(INPUTS, HIDDEN).fit(group[~testing].reset_index(drop=True))

    print(f"1. Made-up patients (Tehran model trained on {(~testing).sum():,} people)")
    _show_people(build_people([dict(zip(FIELDS, case, strict=True)) for case in CASES.values()]), list(CASES), model)

    print("\n2. A made-up man of 55 with high blood pressure, one change at a time (points of risk added)")
    people = build_people([BASE, *(BASE | change for change in CHANGES.values())])
    now, new = current_risk(people), model.risk(people)
    print(f"   starts at: current {now[0]:.1%}, Tehran {new[0]:.1%}")
    print(pd.DataFrame({"change": list(CHANGES), "current": 100 * (now[1:] - now[0]), "Tehran": 100 * (new[1:] - new[0])}).round(1).to_string(index=False))

    print("\n3. Real people neither model was trained on, 20% line")
    test = as_the_app_reads(group[testing].reset_index(drop=True))
    clear = test["earlier_disease"] == 0
    _show_real("Tehran held-out families, 30+ with a risk factor", test, model)
    _show_real("the same, no earlier heart disease", test[clear].reset_index(drop=True), model)
    if args.teaching and args.exam1:
        exam = app_never_trained_on(build_exam(load_teaching(args.teaching), 3), pd.read_csv(args.exam1))
        exam = exam.assign(earlier_disease=0.0, prevalent_stroke=0.0, cluster_new=exam["RANDID"])
        _show_real("Framingham third exam, everyone", exam, model)
        _show_real("the same, with a risk factor", exam[in_tehran_group(exam)].reset_index(drop=True), model)

    print("\n4. Where the Tehran model is weak. The man of part 2, changed to probe it")
    _show_people(build_people([BASE | change for change in PROBES.values()]), list(PROBES), model)
    print(f"\n   All {len(adults):,} Tehran adults aged 30+, Tehran model, 20% line, average of {REPEATS} repeats; met both, of {REPEATS}")
    _show_limits(adults)


if __name__ == "__main__":
    main()
