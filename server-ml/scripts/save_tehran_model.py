"""Train the Tehran model the app uses, and save it with the study data the app needs beside it.

Run from server-ml/ in the environment described in requirements-keras.txt (about 2 minutes):

    .venv-keras/bin/python scripts/save_tehran_model.py --study data/raw/tlgs/pone.0167623.s003.dta \\
        --with-earlier-disease data/raw/tlgs/pone.0167623.s002.dta

Writes to app/resources/:
    tehran_network.json   the weights
    tehran_people.csv     one row per adult aged 30 or over: the 10 inputs, the outcome, whether they are in the group the model
                          learned from, whether their family was held out, and an estimate from a model that never saw their
                          family. It has no participant or family numbers and no dates.

The network is in scripts/tehran_keras.py. Until 2 January 2027 the same design was trained with SciPy
(scripts/tlgs_risk_model.py); docs/CVD_Dataset_Options.md compares the two.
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
from scripts.tehran_keras import INPUTS, TehranKeras

FOLDS, SEED = 5, 42
SOURCE = "Sardarinia et al. 2016, PLoS ONE 11(12):e0167623, doi 10.1371/journal.pone.0167623, CC BY 4.0"


def study_table(free: pd.DataFrame, full: pd.DataFrame) -> pd.DataFrame:
    """Everyone aged 30 or over, with who is held out and which of five parts they are in. Relatives are always together."""
    adults = everyone.first_phase(full, everyone.AT_RISK_AGE)
    at_risk = everyone.at_risk(adults).to_numpy()
    held_out = adults["cluster_new"].isin(everyone.held_out_families(free, full)).to_numpy()
    fold = np.empty(len(adults), int)
    parts = StratifiedGroupKFold(FOLDS, shuffle=True, random_state=SEED).split(adults, adults["cvd"] + 2 * at_risk, adults["cluster_new"])
    for number, (_, rows) in enumerate(parts):
        fold[rows] = number
    table = adults[[*INPUTS, "cvd"]].assign(at_risk=at_risk.astype(int), held_out=held_out.astype(int), fold=fold)
    # Shuffled, so the order says nothing about the order in the source file.
    return table.sample(frac=1, random_state=SEED).reset_index(drop=True)


def unseen_risks(table: pd.DataFrame) -> np.ndarray:
    """An estimate for everyone from a model trained on the other four parts, so it never saw them or their family."""
    risks = np.empty(len(table))
    for part in sorted(table["fold"].unique()):
        inside = (table["fold"] == part).to_numpy()
        risks[inside] = TehranKeras().fit(table[~inside & (table["at_risk"] == 1)]).risk(table[inside])
    return risks


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--study", required=True, help="S3 File of the paper (.dta)")
    parser.add_argument("--with-earlier-disease", required=True, help="S2 File of the paper (.dta)")
    args = parser.parse_args(arguments)
    table = study_table(*(pd.read_stata(path, convert_categoricals=False) for path in (args.study, args.with_earlier_disease)))

    model = TehranKeras().fit(table[(table["at_risk"] == 1) & (table["held_out"] == 0)])
    people = table.assign(unseen_risk=unseen_risks(table).round(4))

    network = {"source": SOURCE, **model.to_app_format()}
    tehran_model.NETWORK_PATH.write_text(json.dumps(network) + "\n", encoding="utf-8")
    people.to_csv(tehran_model.PEOPLE_PATH, index=False, float_format="%g")
    print(f"Saved {tehran_model.NETWORK_PATH.name} and {tehran_model.PEOPLE_PATH.name} ({len(people):,} people, {people['cvd'].sum()} events)")


if __name__ == "__main__":
    main()
