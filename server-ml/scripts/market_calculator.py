"""The Framingham calculator people can already use, beside this project's models, on the same people at the same 20% line.

    .venv/bin/python scripts/market_calculator.py --study data/raw/tlgs/pone.0167623.s003.dta \\
        --with-earlier-disease data/raw/tlgs/pone.0167623.s002.dta

The calculator is the Framingham general cardiovascular 10-year score (D'Agostino et al., Circulation 2008;117:743-753),
in its cholesterol and BMI versions. It is made for ages 30 to 74 with no earlier heart disease or stroke, so only those
people are compared. The models learn from everyone in the group, including people with earlier disease.

To state with it: the calculator was made on Americans and is used as published, while the models learned from other
families of the same Tehran study, which favours them. It also counts heart failure and leg artery disease as events,
which the Tehran outcome does not. The held-out families were used in earlier Tehran tests.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.services.framingham_reference import general_cvd_risk
from scripts import tlgs_everyone as everyone
from scripts import tlgs_overall as overall
from scripts.charls_experiment import score_at_cutoff
from scripts.nhefs_experiment import _fit_and_predict

MODELS = ["neural_network", "random_forest"]
REPEATS = 20
DRAWS = 1000
SCORES = ("auc", "sensitivity", "specificity")

# sex (1 = male, 0 = female) -> coefficients, 10-year baseline survival and centring constant
CHOLESTEROL = {
    1: {"age": 3.06117, "tot_chol": 1.12370, "hdl": -0.93263, "sbp_untreated": 1.93303, "sbp_treated": 1.99881,
        "smoker": 0.65451, "diabetes": 0.57367, "baseline_survival": 0.88936, "centre": 23.9802},
    0: {"age": 2.32888, "tot_chol": 1.20904, "hdl": -0.70833, "sbp_untreated": 2.76157, "sbp_treated": 2.82263,
        "smoker": 0.52873, "diabetes": 0.69154, "baseline_survival": 0.95012, "centre": 26.1931},
}


def calculator_risk(people: pd.DataFrame) -> np.ndarray:
    """10-year risk from the cholesterol version of the published score."""
    c = pd.DataFrame([CHOLESTEROL[int(sex)] for sex in people["sex"]], index=people.index)
    pressure = c["sbp_treated"].where(people["bp_meds"] == 1, c["sbp_untreated"])
    total = sum(c[name] * np.log(people[name]) for name in ("age", "tot_chol", "hdl")) + pressure * np.log(people["sys_bp"])
    total += c["smoker"] * people["current_smoker"] + c["diabetes"] * people["diabetes"]
    return (1 - c["baseline_survival"] ** np.exp(total - c["centre"])).to_numpy()


CALCULATORS = {"Framingham calculator (cholesterol)": calculator_risk, "Framingham calculator (BMI)": general_cvd_risk}


def made_for(people: pd.DataFrame) -> np.ndarray:
    return (people["age"].between(30, 74) & (people["earlier_disease"] == 0)).to_numpy()


def sensitivity_at(outcomes: np.ndarray, risks: np.ndarray, specificity: float) -> float:
    """Share of events found when the line is moved until the specificity is at least this high."""
    lines = np.append(np.unique(risks), np.inf)
    healthy = np.sort(risks[outcomes == 0])
    line = lines[np.argmax(np.searchsorted(healthy, lines) / len(healthy) >= specificity - 1e-9)]
    return float((risks[outcomes == 1] >= line).mean())


def _scores(outcomes: np.ndarray, risks: np.ndarray, calculator: np.ndarray) -> dict:
    score = score_at_cutoff(outcomes, risks)
    level = score_at_cutoff(outcomes, calculator)["specificity"]
    return {**{key: score[key] for key in SCORES}, "found at the calculator's specificity": sensitivity_at(outcomes, risks, level),
            "average risk": score["mean_risk"], "observed": score["observed"]}


def _differences(people: pd.DataFrame, risks: np.ndarray, calculator: np.ndarray) -> str:
    """Model minus calculator with 95% intervals that keep relatives together."""
    outcomes, rng = people["cvd"].to_numpy(), np.random.default_rng(42)
    families = list(pd.Series(range(len(people))).groupby(people["cluster_new"].to_numpy()).indices.values())

    def gap(rows: np.ndarray) -> list[float]:
        ours, theirs = (_scores(outcomes[rows], values[rows], calculator[rows]) for values in (risks, calculator))
        return [ours[key] - theirs[key] for key in (*SCORES, "found at the calculator's specificity")]

    picks = (rng.integers(0, len(families), len(families)) for _ in range(DRAWS))
    low, high = np.percentile([gap(np.concatenate([families[pick] for pick in picked])) for picked in picks], [2.5, 97.5], axis=0)
    names = ("AUC", "sensitivity", "specificity", "found at the same specificity")
    return ", ".join(f"{name} {value:+.3f} ({a:+.3f} to {b:+.3f})" for name, value, a, b in zip(names, gap(np.arange(len(people))), low, high))


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--study", required=True, help="S3 File of the paper (.dta)")
    parser.add_argument("--with-earlier-disease", required=True, help="S2 File of the paper (.dta)")
    args = parser.parse_args(arguments)
    free, full = (pd.read_stata(path, convert_categoricals=False) for path in (args.study, args.with_earlier_disease))
    held_out = everyone.held_out_families(free, full)
    adults = everyone.first_phase(full, 30)

    groups = {"all adults 30-74": adults["age"] >= 30, "30-74 with high blood pressure or raised blood sugar": everyone.at_risk(adults),
              "everyone 50-74": adults["age"] >= 50}
    for label, part in groups.items():
        people = adults[part].reset_index(drop=True)
        keep, testing = made_for(people), people["cluster_new"].isin(held_out).to_numpy()
        compared, test = people[keep], people[keep & testing].reset_index(drop=True)
        outcomes, calculator = compared["cvd"].to_numpy(), calculator_risk(compared)

        print(f"\n{label}, no earlier heart disease: {len(compared):,} people, {outcomes.sum()} events; average of {REPEATS} repeats")
        rows = {name: _scores(outcomes, score(compared), calculator) for name, score in CALCULATORS.items()}
        for name in MODELS:
            runs = Parallel(n_jobs=-1)(delayed(overall.cross_checked)(people, seed, everyone.INPUTS, name) for seed in range(REPEATS))
            rows[name] = pd.DataFrame([_scores(outcomes, run[keep], calculator) for run in runs]).mean()
        print(pd.DataFrame(rows).T.astype(float).round(3).to_string())

        print(f"   held-out families: {len(test)} people, {int(test['cvd'].sum())} events")
        theirs = calculator_risk(test)
        rows = {name: _scores(test["cvd"].to_numpy(), score(test), theirs) for name, score in CALCULATORS.items()}
        ours = {name: _fit_and_predict(name, people[~testing], test, everyone.INPUTS) for name in MODELS}
        rows |= {name: _scores(test["cvd"].to_numpy(), risks, theirs) for name, risks in ours.items()}
        print(pd.DataFrame(rows).T.astype(float).round(3).to_string())
        for name, risks in ours.items():
            print(f"   {name} minus the calculator: {_differences(test, risks, theirs)}")


if __name__ == "__main__":
    main()
