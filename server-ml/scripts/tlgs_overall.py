"""The overall result at 20% for the 12-input Tehran network, adults aged 40 or over with raised blood sugar.

Usage (from server-ml/):
    python scripts/tlgs_overall.py --study data/raw/tlgs/pone.0167623.s003.dta

The model is the app's neural network with the inputs of scripts/tlgs_experiment.py, less heart rate, which had acted
in the wrong direction. Nothing is chosen here. Two overall figures are given:
    1. everyone the model never trained on: the held-out families and the people who joined the study later
    2. everyone from the first phase, each scored once by a model that never saw their family, repeated 50 times

To say with either figure:
    - the later joiners miss the target on their own, and their events are counted within 7 years, not 10
    - adding the two unseen groups together was decided after each had been seen separately
    - the held-out families had been used before, and the raised-sugar group was chosen on the training families,
      which are part of the second figure
Same source and licence as scripts/tlgs_experiment.py. Nothing is saved and the running service is not touched.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.model_selection import StratifiedGroupKFold

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts import tlgs_experiment as study
from scripts.charls_experiment import CUTOFF, score_at_cutoff
from scripts.nhefs_experiment import _fit_and_predict
from scripts.tlgs_risk_model import LATER_YEARS, load_people, outcome_by, split

INPUTS = [name for name in study.INPUT_SETS["app and HDL"] if name != "heart_rate"]
MODEL = "neural_network"
REPEATS = 50
TARGET_AUC = 0.70


def groups(data: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Training families, held-out families and later joiners, all aged 40 or over with raised blood sugar."""
    held_out = study.held_out_families(data)
    first = study.build_cohort(data)
    first = first[(first["age"] >= 40) & study.risk_groups(first)["raised blood sugar"]]
    held = first["cluster_new"].isin(held_out)

    later = split(load_people(data), held_out)[2]
    later = outcome_by(later[later["raised_sugar_40"]], LATER_YEARS)
    high_bp = (later["sys_bp"] >= 140) | (later["dia_bp"] >= 90) | (later["bp_meds"] == 1)
    later = later.assign(prevalent_hyp=high_bp.astype(int)).dropna(subset=INPUTS)
    return tuple(part.reset_index(drop=True) for part in (first[~held], first[held], later))


def cross_checked(people: pd.DataFrame, seed: int, inputs: list[str] = INPUTS, name: str | None = None) -> np.ndarray:
    """Everyone's risk from a model that never saw them or their family."""
    risks = np.empty(len(people))
    folds = StratifiedGroupKFold(5, shuffle=True, random_state=seed)
    for fit_rows, check_rows in folds.split(people, people["cvd"], people["cluster_new"]):
        risks[check_rows] = _fit_and_predict(name or MODEL, people.iloc[fit_rows], people.iloc[check_rows], inputs)
    return risks


def meets_requirement(score: dict) -> bool:
    return bool(score["meets_target"] and score["auc"] > TARGET_AUC)


def _row(label: str, people: pd.DataFrame, risks: np.ndarray) -> dict:
    """Scores with 95% intervals that keep relatives together."""
    outcomes, rng = people["cvd"].to_numpy(), np.random.default_rng(42)
    score = score_at_cutoff(outcomes, risks)
    families = list(pd.Series(range(len(people))).groupby(people["cluster_new"].to_numpy()).indices.values())
    draws = []
    for _ in range(1000):
        rows = np.concatenate([families[pick] for pick in rng.integers(0, len(families), len(families))])
        draws.append(score_at_cutoff(outcomes[rows], risks[rows]))
    ranges = {key: np.percentile([draw[key] for draw in draws], [2.5, 97.5]) for key in ("auc", "sensitivity", "specificity")}
    return {
        "group": label, "people": len(people), "events": int(outcomes.sum()),
        **{key: f"{score[key]:.3f} ({low:.2f}-{high:.2f})" for key, (low, high) in ranges.items()},
        "average risk": f"{score['mean_risk']:.1%}", "observed": f"{score['observed']:.1%}",
        "meets all": "yes" if meets_requirement(score) else "no",
    }


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--study", required=True, help="S3 File of the paper (.dta)")
    args = parser.parse_args(arguments)

    training, held_out, later = groups(pd.read_stata(args.study, convert_categoricals=False))
    unseen = pd.concat([held_out, later], ignore_index=True)
    risks = _fit_and_predict(MODEL, training, unseen, INPUTS)
    is_held_out = np.arange(len(unseen)) < len(held_out)
    print(f"1. Trained on {len(training):,} people ({training['cvd'].sum()} events), {len(INPUTS)} inputs, cut-off {CUTOFF:.0%}")
    print(pd.DataFrame([
        _row("held-out families, 10 years", held_out, risks[is_held_out]),
        _row(f"later joiners, {LATER_YEARS} years", later, risks[~is_held_out]),
        _row("all unseen people together", unseen, risks),
    ]).to_string(index=False))

    everyone = pd.concat([training, held_out], ignore_index=True)
    outcomes = everyone["cvd"].to_numpy()
    repeats = Parallel(n_jobs=-1)(delayed(cross_checked)(everyone, seed) for seed in range(REPEATS))
    scores = pd.DataFrame([score_at_cutoff(outcomes, risks) for risks in repeats])
    met = sum(meets_requirement(score) for score in scores.to_dict("records"))
    print(f"\n2. All {len(everyone):,} first-phase people ({outcomes.sum()} events), each scored by a model that never saw their family")
    print(scores[["auc", "sensitivity", "specificity", "mean_risk", "observed"]].agg(["mean", "min", "max"]).round(3).to_string())
    print(f"   All three targets met in {met} of {REPEATS} repeats")


if __name__ == "__main__":
    main()
