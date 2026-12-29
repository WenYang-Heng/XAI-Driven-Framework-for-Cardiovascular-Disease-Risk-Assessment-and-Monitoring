"""A 10-year risk model from the Tehran study in which every input can only act in its known direction.

Usage (from server-ml/):
    python scripts/tlgs_risk_model.py --study data/raw/tlgs/pone.0167623.s003.dta --save experiments/tehran_risk_model.json

The earlier network (scripts/tlgs_experiment.py) learned that a higher heart rate lowers the risk, because heart rate
has no clear link with events in this file. Here the direction of each input is fixed in advance from the published
Framingham score and clinical knowledge, heart rate is left out, and the model is the average of five small networks.
It learns from all adults aged 30 or over, not only from those with raised blood sugar.

Rules:
    - every choice is made on training families, with relatives kept together
    - both targets must be met in at least 8 of 10 repeats for people aged 40 or over with raised blood sugar
    - of the models within one standard error of the best AUC, the one with the fewest inputs wins. The tie was first
      set at about 0.002 and widened after training scores had been seen, but before any score on unseen people
    - it is then tested on the held-out families (their second use) and on people who joined the study later and
      were never used before; most of those were followed for less than 10 years, so events within 7 years count
Same source and licence as scripts/tlgs_experiment.py. The running service is not touched.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy import special
from scipy.optimize import minimize
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.services import framingham_reference
from scripts import tlgs_experiment as study
from scripts.charls_experiment import report_row, score_at_cutoff

DIRECTIONS = {
    "age": 1, "sex": 1, "current_smoker": 1, "bp_meds": 1, "diabetes": 1, "tot_chol": 1, "hdl": -1, "sys_bp": 1, "glucose": 1,
    "creatinine": 1, "family_history": 1, "triglycerides": 1, "waist": 1,
}
NAMES = list(DIRECTIONS)
INPUT_SETS = {
    "published 8 and glucose": NAMES[:9], "with creatinine and family history": NAMES[:11],
    "with triglycerides and waist too": NAMES,
}
PENALTIES = {4: 3.0, 8: 5.0}  # hidden units: how strongly large weights are held back
MEMBERS = 5
REPEATS = 10
DAYS = 365.25
LATER_YEARS = 7
MODERATE = 0.10  # the app's lower band


class DirectionNetwork:
    """The average of a few one-layer networks whose weights cannot take the wrong sign."""

    def __init__(self, inputs: list[str], hidden: int):
        self.inputs, self.hidden = list(inputs), hidden

    def _logit(self, scaled: np.ndarray, weights: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Each network is a weighted sum of the inputs plus a small hidden layer. Returns its output, layer and last weights."""
        inputs, hidden = len(self.inputs), self.hidden
        straight, start = weights[:inputs], weights[inputs]
        first = weights[inputs + 1:-2 * hidden].reshape(inputs, hidden)
        shift, last = weights[-2 * hidden:-hidden], weights[-hidden:]
        layer = np.tanh(scaled @ first + shift)
        return scaled @ straight + start + layer @ last, layer, last

    def _fit_member(self, scaled: np.ndarray, outcomes: np.ndarray, seed: int) -> np.ndarray:
        rng, inputs, hidden = np.random.default_rng(seed), len(self.inputs), self.hidden
        signs = np.array([DIRECTIONS[name] for name in self.inputs])
        start = np.concatenate([
            np.zeros(inputs), [special.logit(outcomes.mean())],
            (np.abs(rng.normal(0, 0.3, (inputs, hidden))) * signs[:, None]).ravel(),
            rng.normal(0, 0.5, hidden), np.full(hidden, 0.1),
        ])
        one_way = [(0, None) if sign > 0 else (None, 0) for sign in signs]
        limits = one_way + [(None, None)] + [limit for limit in one_way for _ in range(hidden)]
        limits += [(None, None)] * hidden + [(0, None)] * hidden
        held_back = np.full(len(start), PENALTIES[hidden])
        held_back[inputs] = 0
        held_back[-2 * hidden:-hidden] = 0

        def loss(weights: np.ndarray) -> tuple[float, np.ndarray]:
            logit, layer, last = self._logit(scaled, weights)
            error = special.expit(logit) - outcomes
            back = error[:, None] * (1 - layer ** 2) * last
            slope = np.concatenate([scaled.T @ error, [error.sum()], (scaled.T @ back).ravel(), back.sum(axis=0), layer.T @ error])
            fit = np.sum(np.logaddexp(0, logit) - outcomes * logit)
            return fit + 0.5 * np.sum(held_back * weights ** 2), slope + held_back * weights

        return minimize(loss, start, jac=True, method="L-BFGS-B", bounds=limits, options={"maxiter": 2000}).x

    def fit(self, people: pd.DataFrame) -> "DirectionNetwork":
        rows = people[self.inputs].to_numpy(dtype=float)
        self.center, self.spread = rows.mean(axis=0), rows.std(axis=0)
        outcomes = people["cvd"].to_numpy(dtype=float)
        self.members = [self._fit_member((rows - self.center) / self.spread, outcomes, seed) for seed in range(MEMBERS)]
        return self

    def risk_of_rows(self, rows: np.ndarray) -> np.ndarray:
        scaled = (np.asarray(rows, dtype=float) - self.center) / self.spread
        return np.mean([special.expit(self._logit(scaled, weights)[0]) for weights in self.members], axis=0)

    def risk(self, people: pd.DataFrame) -> np.ndarray:
        return self.risk_of_rows(people[self.inputs].to_numpy(dtype=float))

    def to_dict(self) -> dict:
        return {"inputs": self.inputs, "hidden": self.hidden, "center": self.center.tolist(), "spread": self.spread.tolist(),
                "members": [weights.tolist() for weights in self.members]}

    @classmethod
    def from_dict(cls, saved: dict) -> "DirectionNetwork":
        model = cls(saved["inputs"], saved["hidden"])
        model.center, model.spread = np.array(saved["center"]), np.array(saved["spread"])
        model.members = [np.array(weights) for weights in saved["members"]]
        return model


def load_people(data: pd.DataFrame) -> pd.DataFrame:
    """Everyone in the file, both phases, lost early or not."""
    more = {"ceratenin1": "creatinine", "familiy_history": "family_history", "tg1": "triglycerides", "waist1": "waist"}
    people = data.rename(columns={**study.COLUMNS, **more}).dropna(subset=NAMES).reset_index(drop=True)
    raised = (people["glucose"] >= 100) | (people["diabetes"] == 1)
    return people.assign(raised_sugar_40=(people["age"] >= 40) & raised)


def outcome_by(people: pd.DataFrame, years: float) -> pd.DataFrame:
    """People whose outcome by that year is known. Dying of something else counts as having no event."""
    days = years * DAYS
    had_event = (people["CVD1st"] == 1) & (people["CVDsurvival"] <= days)
    known = had_event | (people["CVDsurvival"] >= days) | (people["Death"] == 1)
    return people.assign(cvd=had_event.astype(int))[known].reset_index(drop=True)


def split(people: pd.DataFrame, held_out: set) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Training families, held-out families, and later joiners who are not related to anyone in training."""
    first, held = people["phase"] == 1, people["cluster_new"].isin(held_out)
    training = people[first & ~held]
    later = people[(people["phase"] == 2) & ~people["cluster_new"].isin(training["cluster_new"])]
    return tuple(part.reset_index(drop=True) for part in (training, people[first & held], later))


def choose(rows: list[dict]) -> dict | None:
    """The simplest model within one standard error of the best, by the rules at the top of this file."""
    tied = [row for row in rows if row["both"] >= 0.8 and row["behind"] <= row["error"]]
    return min(tied, key=lambda row: (row["inputs"], -row["auc"]), default=None)


def _cross_validated(training: pd.DataFrame, names: list[str], hidden: int, only_group: bool, seed: int) -> np.ndarray:
    group, risks = training["raised_sugar_40"], np.empty(len(training))
    folds = StratifiedGroupKFold(5, shuffle=True, random_state=seed)
    for fit_rows, check_rows in folds.split(training, training["cvd"] + 2 * group, training["cluster_new"]):
        fitting = training.iloc[fit_rows]
        model = DirectionNetwork(names, hidden).fit(fitting[fitting["raised_sugar_40"]] if only_group else fitting)
        risks[check_rows] = model.risk(training.iloc[check_rows])
    return risks


def compare(training: pd.DataFrame) -> list[dict]:
    setups = [(label, hidden, only) for label in INPUT_SETS for hidden in PENALTIES for only in (True, False)]
    runs = Parallel(n_jobs=-1)(delayed(_cross_validated)(training, INPUT_SETS[label], hidden, only, seed)
                               for label, hidden, only in setups for seed in range(REPEATS))
    group = training["raised_sugar_40"].to_numpy()
    outcomes, families = training["cvd"].to_numpy(), training["cluster_new"][group].to_numpy()
    rows, averages = [], []
    for index, (label, hidden, only) in enumerate(setups):
        repeats = runs[index * REPEATS:(index + 1) * REPEATS]
        scores = [score_at_cutoff(outcomes[group], risks[group]) for risks in repeats]
        averages.append(np.mean(repeats, axis=0)[group])
        rows.append({
            "label": label, "hidden": hidden, "learns from": "raised sugar" if only else "everyone", "inputs": len(INPUT_SETS[label]),
            **{key: float(np.mean([score[key] for score in scores])) for key in ("auc", "sensitivity", "specificity", "mean_risk")},
            "both": float(np.mean([score["meets_target"] for score in scores])),
            "auc everyone": float(np.mean([roc_auc_score(outcomes, risks) for risks in repeats])),
        })
    passing = [index for index, row in enumerate(rows) if row["both"] >= 0.8]
    best = max(passing or range(len(rows)), key=lambda index: rows[index]["auc"])
    members = list(pd.Series(range(len(families))).groupby(families).indices.values())
    rng = np.random.default_rng(1)
    draws = [np.concatenate([members[pick] for pick in rng.integers(0, len(members), len(members))]) for _ in range(300)]
    for row, average in zip(rows, averages, strict=True):
        def gap(people: np.ndarray, average: np.ndarray = average) -> float:
            seen = outcomes[group][people]
            return roc_auc_score(seen, averages[best][people]) - roc_auc_score(seen, average[people])
        row |= {"behind": gap(np.arange(len(families))), "error": float(np.std([gap(draw) for draw in draws]))}
    return rows


def _show(label: str, people: pd.DataFrame, model: DirectionNetwork) -> None:
    outcomes, everyone = people["cvd"].to_numpy(), len(people)
    print(f"   {label}: {everyone:,} people, {outcomes.sum()} events")
    rows = [report_row("this model", outcomes, model.risk(people), True)]
    in_range = people["age"].between(30, 74)
    rows.append(report_row("published Framingham (30-74)", outcomes[in_range], framingham_reference.general_cvd_risk(people[in_range]), True))
    print(pd.DataFrame(rows).to_string(index=False))
    lower = score_at_cutoff(outcomes, model.risk(people), MODERATE)
    print(f"   this model at the app's {MODERATE:.0%} line (moderate or high): sensitivity {lower['sensitivity']:.3f}, "
          f"specificity {lower['specificity']:.3f}, {lower['flagged']:.0%} flagged")


def _bands(people: pd.DataFrame, model: DirectionNetwork) -> pd.DataFrame:
    risks = model.risk(people)
    band = pd.cut(risks, [0, 0.05, 0.1, 0.2, 0.3, 1], right=False, labels=["under 5%", "5-10%", "10-20%", "20-30%", "30% or more"])
    table = pd.DataFrame({"estimated": risks, "observed": people["cvd"]}).groupby(band, observed=True).agg(
        people=("observed", "size"), estimated=("estimated", "mean"), observed=("observed", "mean"))
    return table.assign(**{key: table[key].map("{:.1%}".format) for key in ("estimated", "observed")})


def _other_split(people: pd.DataFrame, names: list[str], hidden: int, seed: int) -> dict:
    """The same split of families as the 100 used for the earlier network."""
    families = np.sort(people.loc[people["raised_sugar_40"], "cluster_new"].unique())
    held = people["cluster_new"].isin(np.random.default_rng(1000 + seed).choice(families, int(0.2 * len(families)), replace=False))
    testing = people[held & people["raised_sugar_40"]]
    return score_at_cutoff(testing["cvd"].to_numpy(), DirectionNetwork(names, hidden).fit(people[~held]).risk(testing))


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--study", required=True, help="S3 File of the paper (.dta)")
    parser.add_argument("--save", type=Path, help="where to write the trained model (weights only, no patients)")
    args = parser.parse_args(arguments)

    data = pd.read_stata(args.study, convert_categoricals=False)
    everyone = load_people(data)
    training, held_out, later = split(everyone, study.held_out_families(data))
    training, held_out = outcome_by(training, 10), outcome_by(held_out, 10)

    print(f"1. Training families only: {len(training):,} adults aged 30+, {training['cvd'].sum()} events; "
          f"scored on the {training['raised_sugar_40'].sum():,} aged 40+ with raised blood sugar")
    rows = compare(training)
    print(pd.DataFrame(rows).sort_values("auc", ascending=False).round(4).to_string(index=False))
    choice = choose(rows)
    if choice is None:
        print("   No model met the rule")
        return
    names, hidden, only = INPUT_SETS[choice["label"]], choice["hidden"], choice["learns from"] == "raised sugar"
    print(f"   Chosen: {choice['label']}, {hidden} hidden units, learns from {choice['learns from']}")
    model = DirectionNetwork(names, hidden).fit(training[training["raised_sugar_40"]] if only else training)

    print("\n2. Held-out families, 10 years (their second use)")
    _show("40+ with raised blood sugar", held_out[held_out["raised_sugar_40"]].reset_index(drop=True), model)
    _show("everyone 30+", held_out, model)

    print(f"\n3. People who joined later, events within {LATER_YEARS} years (never used before)")
    later = outcome_by(later, LATER_YEARS)
    _show("40+ with raised blood sugar", later[later["raised_sugar_40"]].reset_index(drop=True), model)
    _show("everyone 30+", later, model)

    print("\n4. Estimated against observed 10-year risk, held-out families, everyone 30+")
    print(_bands(held_out, model).to_string())

    if not only:
        print("\n5. 100 other splits of the families, 40+ with raised blood sugar")
        people = outcome_by(everyone[everyone["phase"] == 1], 10)
        splits = pd.DataFrame(Parallel(n_jobs=-1)(delayed(_other_split)(people, names, hidden, seed) for seed in range(100)))
        print(splits[["auc", "sensitivity", "specificity", "mean_risk", "observed"]].agg(["mean", "std"]).round(3).to_string())
        print(f"   both targets met in {splits['meets_target'].sum()} of 100")

    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        args.save.write_text(json.dumps(model.to_dict()))
        print(f"\nSaved to {args.save}")


if __name__ == "__main__":
    main()
