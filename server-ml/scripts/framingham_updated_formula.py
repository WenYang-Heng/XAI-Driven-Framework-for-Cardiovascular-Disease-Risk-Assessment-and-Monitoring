"""The published Framingham formula, adjusted to this project's Framingham data and with blood glucose added.

    .venv/bin/python scripts/framingham_updated_formula.py --teaching data/raw/framingham_teaching.csv

Why: a model that learns everything from about 300 events misjudges known effects such as smoking. This one starts from the
2008 formula (BMI version, no HDL needed) and learns only how far to move from it. The size of the moves is held back by a
penalty chosen by cross-validation. The overall level of risk stays the paper's: how far each exam's recorded events are
from it is worked out while fitting and then left out, because the file does not record heart failure, mini-strokes or
leg artery disease.

People, outcomes and the comparison with the MySihatPal website are those of scripts/framingham_market_match.py.

Inputs were chosen on training people by fit alone: the fewest, glucose included, within 0.001 of the best log loss.
Whether a version meets 70% / 60% played no part in it.

To state with it: the published formula alone does about as well. It was made from the Framingham study, so it may have been
fitted on some of these same people, and nobody here is surely new to it. The held-out people had been used before. The targets are met
at the third exam only, not at the first two. Nothing is saved and the running service is not touched.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy.optimize import minimize
from sklearn.model_selection import StratifiedKFold

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.services.framingham_reference import general_cvd_risk
from scripts import framingham_market_match as match
from scripts import same_inputs as same
from scripts.charls_experiment import _intervals, score_at_cutoff

PUBLISHED = ["sex", "age", "sys_bp", "bp_meds", "current_smoker", "diabetes", "bmi"]
INPUT_SETS = {
    "8: published + glucose": [*PUBLISHED, "glucose"],
    "9: + cholesterol": [*PUBLISHED, "glucose", "tot_chol"],
    "10: + cigarettes": [*PUBLISHED, "glucose", "tot_chol", "cigs_per_day"],
    "12: + diastolic, heart rate, hypertension": [*PUBLISHED, "glucose", "tot_chol", "dia_bp", "heart_rate", "prevalent_hyp"],
}
CHOSEN = "8: published + glucose"
WORTH_ADDING = 0.001  # log loss an extra input must save
LOGARITHMS = {"age", "sys_bp", "bmi", "glucose", "tot_chol"}
PENALTIES = (1, 10, 30, 100, 300, 1000, 3000)
EXAMS = (1, 2, 3)
REPEATS = 50
OTHER_EXAM_AGES = (30, 44, 55)
TOOLS = {"MySihatPal website": same.website_risk, "published formula (BMI)": general_cvd_risk}


def _columns(people: pd.DataFrame, inputs: list[str]) -> np.ndarray:
    return np.column_stack([np.log(people[name]) if name in LOGARITHMS else people[name] for name in inputs]).astype(float)


class UpdatedFormula:
    """10-year risk = 1 - exp(-published rate x exp(adjustments)). The adjustments are zero for the average third-exam person."""

    def __init__(self, inputs: list[str], penalty: float) -> None:
        self.inputs, self.penalty = inputs, penalty

    def fit(self, people: pd.DataFrame) -> "UpdatedFormula":
        values = _columns(people, self.inputs)
        third = values[(people["exam"] == 3).to_numpy()]
        self.average, self.spread = third.mean(axis=0), third.std(axis=0)
        levels = np.column_stack([people["exam"] == exam for exam in EXAMS]).astype(float)
        table = np.column_stack([levels, (values - self.average) / self.spread])
        penalties = np.array([0.0] * len(EXAMS) + [self.penalty] * len(self.inputs))
        published, event, weight = self._published(people), people["any_event"].to_numpy(), people["weight"].to_numpy()

        def misfit(moves: np.ndarray) -> tuple[float, np.ndarray]:
            rate = np.exp(np.clip(published + table @ moves, -30, 5))
            risk = np.maximum(-np.expm1(-rate), 1e-12)
            slope = weight * (event * rate * np.exp(-rate) / risk - (1 - event) * rate)
            likelihood = (weight * (event * np.log(risk) - (1 - event) * rate)).sum()
            return -likelihood + 0.5 * (penalties * moves**2).sum(), penalties * moves - table.T @ slope

        moves = minimize(misfit, np.zeros(table.shape[1]), jac=True, method="L-BFGS-B").x
        self.exam_levels, self.moves = dict(zip(EXAMS, moves)), moves[len(EXAMS):]
        return self

    @staticmethod
    def _published(people: pd.DataFrame) -> np.ndarray:
        return np.log(-np.log(1 - general_cvd_risk(people)))

    def predict(self, people: pd.DataFrame, exam_level: int | None = None) -> np.ndarray:
        """Leave exam_level out for the paper's level of risk; give an exam to match the events recorded after it."""
        adjustments = ((_columns(people, self.inputs) - self.average) / self.spread) @ self.moves
        return -np.expm1(-np.exp(self._published(people) + adjustments + self.exam_levels.get(exam_level, 0.0)))


def _folds(people: pd.DataFrame, seed: int):
    return StratifiedKFold(5, shuffle=True, random_state=seed).split(people, people["cvd"] + people["any_event"])


def best_penalty(people: pd.DataFrame, inputs: list[str], repeats: int = 1) -> tuple[float, float]:
    """The penalty with the lowest log loss on unseen third-exam people, and that log loss."""
    third, losses = people[people["exam"] == 3], np.zeros(len(PENALTIES))
    for seed in range(100, 100 + repeats):
        for _, check in _folds(third, seed):
            unseen = third.iloc[check]
            seen = people[~people["RANDID"].isin(unseen["RANDID"])]
            for index, penalty in enumerate(PENALTIES):
                risks = np.clip(UpdatedFormula(inputs, penalty).fit(seen).predict(unseen, exam_level=3), 1e-9, 1 - 1e-9)
                losses[index] -= (unseen["weight"] * np.where(unseen["any_event"] == 1, np.log(risks), np.log(1 - risks))).sum()
    losses /= repeats * third["weight"].sum()
    return PENALTIES[int(np.argmin(losses))], float(losses.min())


def fewest_worth_having(losses: dict[str, float]) -> str:
    good = [label for label, loss in losses.items() if loss <= min(losses.values()) + WORTH_ADDING]
    return min(good, key=lambda label: len(INPUT_SETS[label]))


def cross_checked(everyone: pd.DataFrame, inputs: list[str], exam: int, seed: int) -> np.ndarray:
    """Risks for one exam's people from formulas that saw none of their exams; the penalty is chosen again each time."""
    people = everyone[everyone["exam"] == exam]
    risks = np.empty(len(people))
    for _, check in _folds(people, seed):
        seen = everyone[~everyone["RANDID"].isin(people["RANDID"].iloc[check])]
        risks[check] = UpdatedFormula(inputs, best_penalty(seen, inputs)[0]).fit(seen).predict(people.iloc[check])
    return risks


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--teaching", required=True, help="Framingham teaching file (.csv)")
    args = parser.parse_args(arguments)
    data = match.load_teaching(args.teaching)
    everyone = pd.concat([match.build_exam(data, exam).assign(exam=exam) for exam in EXAMS], ignore_index=True)
    held_out = everyone["RANDID"].isin(match.held_out_people(data))
    training, third = everyone[~held_out], everyone[everyone["exam"] == 3].reset_index(drop=True)
    test = everyone[held_out & (everyone["exam"] == 3)].reset_index(drop=True)

    found = Parallel(n_jobs=-1)(delayed(best_penalty)(training, inputs, 5) for inputs in INPUT_SETS.values())
    print("1. Inputs, by fit on training people only (penalty, log loss)")
    for label, (penalty, loss) in zip(INPUT_SETS, found):
        print(f"   {label}: {penalty}, {loss:.5f}")
    print(f"   Fewest within {WORTH_ADDING}: {fewest_worth_having({label: loss for label, (_, loss) in zip(INPUT_SETS, found)})}. Fixed choice: {CHOSEN}")

    inputs = INPUT_SETS[CHOSEN]
    runs = Parallel(n_jobs=-1)(delayed(cross_checked)(everyone, inputs, 3, seed) for seed in range(REPEATS))
    print(f"\n2. Everyone at the third exam ({len(third):,}, {third['cvd'].sum()} events), average of {REPEATS} repeats")
    match._show({"updated formula": pd.DataFrame([match.report(third, run) for run in runs]).mean(),
                 **{tool: match.report(third, risk(third)) for tool, risk in TOOLS.items()}})
    print(f"   95% intervals: {_intervals(third['cvd'].to_numpy(), np.mean(runs, axis=0))}")

    model = UpdatedFormula(inputs, found[list(INPUT_SETS).index(CHOSEN)][0]).fit(training)
    risks = model.predict(test)
    print(f"\n3. Held-out people, used before ({len(test)}, {test['cvd'].sum()} events)")
    match._show({"updated formula": match.report(test, risks), **{tool: match.report(test, risk(test)) for tool, risk in TOOLS.items()}})
    print(f"   95% intervals: {_intervals(test['cvd'].to_numpy(), risks)}")

    print("\n4. The first two exams, where HDL was not measured, so without MySihatPal")
    rows = {}
    for exam in (1, 2):
        people = everyone[everyone["exam"] == exam].reset_index(drop=True)
        risks = cross_checked(everyone, inputs, exam, 0)
        for age in OTHER_EXAM_AGES:
            group = (people["age"] >= age).to_numpy()
            score = score_at_cutoff(people["cvd"].to_numpy()[group], risks[group])
            rows[f"exam {exam}, ages {age}+"] = {
                "people": group.sum(), "AUC": score["auc"], "sensitivity": score["sensitivity"], "specificity": score["specificity"],
                "average risk": score["mean_risk"], "observed": match.observed_risk(people[group]),
            }
    match._show(rows)


if __name__ == "__main__":
    main()
