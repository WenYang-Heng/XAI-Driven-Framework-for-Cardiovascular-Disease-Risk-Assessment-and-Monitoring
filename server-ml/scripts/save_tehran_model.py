"""Train the Tehran model the app uses, and save it with the study data the app needs beside it.

    .venv/bin/python scripts/save_tehran_model.py --study data/raw/tlgs/pone.0167623.s003.dta \\
        --with-earlier-disease data/raw/tlgs/pone.0167623.s002.dta

Writes to app/resources/:
    tehran_network.json   the weights
    tehran_people.csv     one row per adult aged 30 or over: the 10 inputs, the outcome, whether they are in the group the model
                          learned from, whether their family was held out, and an estimate from a model that never saw their
                          family. It has no participant or family numbers and no dates.

The network is the one tested in scripts/compare_test_cases.py: same people, same held-out families, same settings.
The app uses the table for "a typical person of the same age", similar estimates, accuracy, fairness and drift.
Data: Sardarinia et al. 2016, PLoS ONE 11(12):e0167623 (doi 10.1371/journal.pone.0167623), CC BY 4.0. Say so wherever it is shared.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.services import tehran_model
from scripts import tlgs_everyone as everyone
from scripts.compare_test_cases import HIDDEN, INPUTS  # importing this also sets the direction of earlier disease
from scripts.tlgs_risk_model import DirectionNetwork

FOLDS, SEED = 5, 42
SOURCE = "Sardarinia et al. 2016, PLoS ONE 11(12):e0167623, doi 10.1371/journal.pone.0167623, CC BY 4.0"


def build(free: pd.DataFrame, full: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    adults = everyone.first_phase(full, everyone.AT_RISK_AGE)
    at_risk = everyone.at_risk(adults).to_numpy()
    held_out = adults["cluster_new"].isin(everyone.held_out_families(free, full)).to_numpy()
    model = DirectionNetwork(INPUTS, HIDDEN).fit(adults[at_risk & ~held_out].reset_index(drop=True))

    fold, unseen = np.empty(len(adults), int), np.empty(len(adults))
    parts = StratifiedGroupKFold(FOLDS, shuffle=True, random_state=SEED).split(adults, adults["cvd"] + 2 * at_risk, adults["cluster_new"])
    for number, (fit_rows, check_rows) in enumerate(parts):
        fitting = adults.iloc[fit_rows][at_risk[fit_rows]].reset_index(drop=True)
        fold[check_rows] = number
        unseen[check_rows] = DirectionNetwork(INPUTS, HIDDEN).fit(fitting).risk(adults.iloc[check_rows])

    people = adults[[*INPUTS, "cvd"]].assign(
        at_risk=at_risk.astype(int), held_out=held_out.astype(int), fold=fold, unseen_risk=unseen.round(4),
    )
    # Shuffled, so the order says nothing about the order in the source file.
    return {"source": SOURCE, **model.to_dict()}, people.sample(frac=1, random_state=SEED).reset_index(drop=True)


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--study", required=True, help="S3 File of the paper (.dta)")
    parser.add_argument("--with-earlier-disease", required=True, help="S2 File of the paper (.dta)")
    args = parser.parse_args(arguments)
    network, people = build(*(pd.read_stata(path, convert_categoricals=False) for path in (args.study, args.with_earlier_disease)))
    tehran_model.NETWORK_PATH.write_text(json.dumps(network) + "\n", encoding="utf-8")
    people.to_csv(tehran_model.PEOPLE_PATH, index=False, float_format="%g")
    print(f"Saved {tehran_model.NETWORK_PATH.name} and {tehran_model.PEOPLE_PATH.name} ({len(people):,} people, {people['cvd'].sum()} events)")


if __name__ == "__main__":
    main()
