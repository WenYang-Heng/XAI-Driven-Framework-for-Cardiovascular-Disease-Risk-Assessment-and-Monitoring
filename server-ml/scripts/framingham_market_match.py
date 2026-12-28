"""Framingham models whose percentage means the same as a market calculator's, at the same 20% line.

    .venv/bin/python scripts/framingham_market_match.py --teaching data/raw/framingham_teaching.csv

Who: people at the third Framingham exam (ages 44 to 81) with no earlier heart disease or stroke. It is the only exam with
HDL cholesterol, which the MySihatPal calculator needs.

What the percentage means: the 10-year risk of a first heart attack, angina, other coronary disease, coronary death or
stroke. People who die of something else count as follow-up ending, as in a Cox model. The calculator's own
percentage also counts heart failure, mini-strokes and leg artery disease, which this file does not record.

What sensitivity and specificity count: the app's outcome, a first heart attack, coronary death or stroke within 10 years.
The same line is also scored on the wider outcome the percentage is about; that is the stricter test.

How it was chosen, on training people only: CHOSEN is the best-fitting setup that met both targets in at least 9 of 10
cross-validations, had an average risk within 1.5 points of the observed one, an average gap to the calculator under
5 points, and blood glucose as an input. Held-out people are scored once. Nothing is saved; the running service is not touched.

To state with it: the chosen setup missed sensitivity on the held-out people (43 of 67 events found, 47 needed). It meets both
targets on average over everyone, by a small margin. The gap is an average, not a limit for each person. See
docs/CVD_Dataset_Options.md.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts import market_calculator as market
from scripts import same_inputs as same
from scripts.charls_experiment import CUTOFF, _intervals, score_at_cutoff
from scripts.framingham_followup_experiment import held_out_people
from scripts.teaching_dataset_experiment import load_teaching

TEN_YEARS = 3652.5  # days
SERVICE_INPUTS = ["sex", "age", "current_smoker", "cigs_per_day", "bp_meds", "prevalent_hyp", "diabetes", "tot_chol",
                  "sys_bp", "dia_bp", "bmi", "heart_rate", "glucose"]
WITHOUT_HDL = [name for name in same.INPUTS if name != "hdl"]
INPUT_SETS = {
    "the app's 13": SERVICE_INPUTS,
    "8: calculator's without HDL + glucose": [*WITHOUT_HDL, "glucose"],
    "9: calculator's without HDL + glucose, BMI": [*WITHOUT_HDL, "glucose", "bmi"],
    "9: calculator's without HDL + glucose, cigarettes": [*WITHOUT_HDL, "glucose", "cigs_per_day"],
}
MODELS = ("logistic_regression", "networks")
TRAINING = {"exam 3": (3,), "exams 1-3": (1, 2, 3)}
CHOSEN = ("networks", "exams 1-3", "9: calculator's without HDL + glucose, BMI")

NETWORKS = 5  # averaged, so that the result depends less on a random start
SEARCH_REPEATS, FINAL_REPEATS = 10, 50
MINIMUM_PASSES, MAXIMUM_MISCALIBRATION, MAXIMUM_GAP = 9, 0.015, 0.05
CALCULATOR_TOP = 0.30  # the website shows anything above as "> 30%"
OLDEST_FOR_CALCULATOR = 74


def _first_event(people: pd.DataFrame, events: dict[str, str]) -> np.ndarray:
    """Days from the exam to the first of these events; infinity if none was recorded."""
    days = [np.where((people[event] == 1) & (people[day] > people["TIME"]), people[day] - people["TIME"], np.inf)
            for event, day in events.items()]
    return np.min(days, axis=0)


def follow_up_weights(people: pd.DataFrame) -> np.ndarray:
    """Weights that treat a death from something else as follow-up ending, worked out within age bands.

    Those people get 0. Everyone else counts for 1 / (share of their age band still followed at that time).
    """
    weights, bands = np.zeros(len(people)), np.digitize(people["age"], [55, 65])
    days, ended = people["days"].to_numpy(), people["other_death"].to_numpy() == 1
    for band in np.unique(bands):
        rows = bands == band
        endings = np.sort(days[rows & ended])
        still_followed = np.cumprod([1.0, *(1 - 1 / (days[rows] >= day).sum() for day in endings)])
        weights[rows] = 1 / still_followed[np.searchsorted(endings, days[rows], side="left")]
    return np.where(ended, 0, weights)


def observed_risk(people: pd.DataFrame) -> float:
    """10-year risk seen in these people (Kaplan-Meier), with deaths from something else as follow-up ending."""
    days, event = people["days"].to_numpy(), people["any_event"].to_numpy() == 1
    return float(1 - np.prod([1 - (event & (days == day)).sum() / (days >= day).sum() for day in np.unique(days[event])]))


def build_exam(data: pd.DataFrame, period: int) -> pd.DataFrame:
    needed = [*SERVICE_INPUTS, *(["hdl"] if period == 3 else [])]
    people = data[(data["PERIOD"] == period) & (data["PREVCHD"] == 0) & (data["prevalent_stroke"] == 0)]
    people = people.dropna(subset=needed).reset_index(drop=True)
    service = _first_event(people, {"CVD": "TIMECVD"})
    wide = _first_event(people, {"CVD": "TIMECVD", "ANYCHD": "TIMECHD", "STROKE": "TIMESTRK"})
    death = _first_event(people, {"DEATH": "TIMEDTH"})
    people = people[["RANDID", *SERVICE_INPUTS, "hdl"]].astype({name: float for name in SERVICE_INPUTS}).assign(
        cvd=(service <= TEN_YEARS).astype(int), any_event=(wide <= TEN_YEARS).astype(int),
        other_death=((death <= TEN_YEARS) & (wide > TEN_YEARS)).astype(int),
        days=np.minimum(np.minimum(wide, death), TEN_YEARS), third_exam=float(period == 3),
    )
    return people.assign(weight=follow_up_weights(people))


def fit_and_predict(name: str, train: pd.DataFrame, other: pd.DataFrame, inputs: list[str], seed: int = 0) -> np.ndarray:
    columns = [*inputs, "third_exam"] if train["third_exam"].nunique() > 1 else inputs
    if name == "logistic_regression":
        model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000))
        model.fit(train[columns], train["any_event"], logisticregression__sample_weight=train["weight"])
        return model.predict_proba(other[columns])[:, 1]

    # scikit-learn's networks take no weights, so a person with weight 1.1 has a 10% chance of appearing twice.
    risks, weights = [], train["weight"].to_numpy()
    for number in range(NETWORKS):
        extra = np.random.default_rng(1000 * seed + number).random(len(train)) < weights % 1
        rows = train.iloc[np.repeat(np.arange(len(train)), (np.floor(weights) + extra).astype(int))]
        alpha = 5 if "third_exam" in columns else 3
        network = MLPClassifier((16,), alpha=alpha, max_iter=1000, random_state=number)
        model = make_pipeline(StandardScaler(), network).fit(rows[columns], rows["any_event"])
        risks.append(model.predict_proba(other[columns])[:, 1])
    return np.mean(risks, axis=0)


def cross_checked(exams: dict[int, pd.DataFrame], setup: tuple[str, str, str], seed: int) -> np.ndarray:
    """Each third-exam person's risk from a model that saw none of that person's exams."""
    name, training, inputs = setup
    people, risks = exams[3], np.empty(len(exams[3]))
    folds = StratifiedKFold(5, shuffle=True, random_state=seed)
    for _, check in folds.split(people, people["cvd"] + people["any_event"]):
        unseen = people["RANDID"].iloc[check]
        train = pd.concat([exams[period][~exams[period]["RANDID"].isin(unseen)] for period in TRAINING[training]], ignore_index=True)
        risks[check] = fit_and_predict(name, train, people.iloc[check], INPUT_SETS[inputs], seed)
    return risks


def gap_to_calculator(people: pd.DataFrame, risks: np.ndarray) -> dict:
    """Model minus website, for the ages the calculator is made for. Both stop at 30%, as the website does."""
    made_for = (people["age"] <= OLDEST_FOR_CALCULATOR).to_numpy()
    gaps = np.minimum(risks[made_for], CALCULATOR_TOP) - same.website_risk(people[made_for])
    return {"average gap": float(gaps.mean()), "typical gap": float(np.abs(gaps).mean()), "within 5 points": float((np.abs(gaps) < 0.05).mean())}


def report(people: pd.DataFrame, risks: np.ndarray) -> dict:
    service, wide = (score_at_cutoff(people[outcome].to_numpy(), risks) for outcome in ("cvd", "any_event"))
    chances = np.clip(risks, 1e-6, 1 - 1e-6)
    surprise = -np.where(people["any_event"] == 1, np.log(chances), np.log(1 - chances))
    return {
        "AUC": service["auc"], "sensitivity": service["sensitivity"], "specificity": service["specificity"],
        "wider AUC": wide["auc"], "wider sens.": wide["sensitivity"], "wider spec.": wide["specificity"],
        "average risk": service["mean_risk"], "observed": observed_risk(people), **gap_to_calculator(people, risks),
        "log loss": float(np.average(surprise, weights=people["weight"])), "meets 70% / 60%": float(service["meets_target"]),
    }


def repeated(exams: dict[int, pd.DataFrame], setup: tuple[str, str, str], repeats: int) -> pd.Series:
    return pd.DataFrame([report(exams[3], cross_checked(exams, setup, seed)) for seed in range(repeats)]).mean()


def acceptable(row: pd.Series) -> bool:
    return bool(row["meets 70% / 60%"] * SEARCH_REPEATS >= MINIMUM_PASSES - 1e-9
                and abs(row["average risk"] - row["observed"]) <= MAXIMUM_MISCALIBRATION and row["typical gap"] < MAXIMUM_GAP)


def _show(rows: dict) -> None:
    print(pd.DataFrame(rows).T.astype(float).round(3).to_string())


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--teaching", required=True, help="Framingham teaching file (.csv)")
    parser.add_argument("--skip-search", action="store_true", help="score only the chosen setup")
    args = parser.parse_args(arguments)
    data = load_teaching(args.teaching)
    held_out = held_out_people(data)
    everyone = {period: build_exam(data, period) for period in (1, 2, 3)}
    training = {period: exam[~exam["RANDID"].isin(held_out)].reset_index(drop=True) for period, exam in everyone.items()}
    test = everyone[3][everyone[3]["RANDID"].isin(held_out)].reset_index(drop=True)
    tools = {"MySihatPal website": same.website_risk, "published formula": market.calculator_risk}

    if not args.skip_search:
        setups = [(name, exams, inputs) for name in MODELS for exams in TRAINING for inputs in INPUT_SETS]
        print(f"1. Training people only ({len(training[3]):,}), {SEARCH_REPEATS} cross-validations, {CUTOFF:.0%} line")
        rows = Parallel(n_jobs=-1)(delayed(repeated)(training, setup, SEARCH_REPEATS) for setup in setups)
        _show(dict(zip(setups, rows)))
        passed = {setup: row["log loss"] for setup, row in zip(setups, rows) if acceptable(row)}
        print(f"   Acceptable: {len(passed)}. Best fit: {min(passed, key=passed.get) if passed else 'none'}. Fixed choice: {CHOSEN}")

    name, exams, inputs = CHOSEN
    train = pd.concat([training[period] for period in TRAINING[exams]], ignore_index=True)
    risks = fit_and_predict(name, train, test, INPUT_SETS[inputs])
    print(f"\n2. Held-out people, scored once: {len(test)}, {test['cvd'].sum()} with a heart attack, coronary death or stroke, "
          f"{test['any_event'].sum()} with angina and other coronary disease counted")
    _show({"chosen model": report(test, risks), **{tool: report(test, risk(test)) for tool, risk in tools.items()}})
    print(f"   95% intervals, chosen model: {_intervals(test['cvd'].to_numpy(), risks)}")

    people = everyone[3]
    runs = Parallel(n_jobs=-1)(delayed(cross_checked)(everyone, CHOSEN, seed) for seed in range(FINAL_REPEATS))
    print(f"\n3. Everyone at the third exam ({len(people):,}, {people['cvd'].sum()} events), always scored by a model that never saw them, "
          f"average of {FINAL_REPEATS} repeats")
    _show({"chosen model": pd.DataFrame([report(people, run) for run in runs]).mean(), **{tool: report(people, risk(people)) for tool, risk in tools.items()}})
    print(f"   95% intervals, chosen model: {_intervals(people['cvd'].to_numpy(), np.mean(runs, axis=0))}")


if __name__ == "__main__":
    main()
