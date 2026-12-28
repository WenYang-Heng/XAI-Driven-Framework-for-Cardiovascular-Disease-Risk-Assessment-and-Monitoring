"""The Tehran models beside a Framingham calculator on the market, both with the same 8 inputs, at the same 20% line.

    .venv/bin/python scripts/same_inputs.py --study data/raw/tlgs/pone.0167623.s003.dta \\
        --with-earlier-disease data/raw/tlgs/pone.0167623.s002.dta

The calculator is the one on mysihatpal.com.my/heart-protected, read from the page's own code on 26 December 2026. It uses
the points table of the Framingham general cardiovascular score (D'Agostino et al., Circulation 2008;117:743-753). Over 20%
is high risk, and anyone with diabetes is shown as high risk whatever their percentage. Both ways are shown, and the models are
also shown with that same diabetes rule. The published formula is beside them.

Compared: Tehran adults aged 30 to 74 with no earlier heart disease, the people the score was made for. The models learn
only from such people and always predict for families they never saw.

To state with it: the calculator was made on Americans and is used as published, while the models learned from other families
of the same Tehran study, which favours them. The held-out families were used in earlier Tehran tests.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts import market_calculator as market
from scripts import tlgs_everyone as everyone
from scripts import tlgs_overall as overall
from scripts.charls_experiment import score_at_cutoff
from scripts.nhefs_experiment import _fit_and_predict

INPUTS = ["sex", "age", "tot_chol", "hdl", "sys_bp", "bp_meds", "current_smoker", "diabetes"]
INPUT_SETS = {
    "the same 8 inputs": INPUTS,
    "the same 8 inputs + blood glucose": [*INPUTS, "glucose"],
    "all 12 Tehran inputs": overall.INPUTS,
}
MODELS = ["neural_network", "random_forest", "logistic_regression"]
REPEATS = 20
MG_DL_PER_MMOL_L = 38.67  # cholesterol

# Points by sex (1 = male, 0 = female). Each list has one more entry than its limits; a value on a limit takes the higher band.
AGE_LIMITS = [35, 40, 45, 50, 55, 60, 65, 70, 75]
AGE = {1: [0, 2, 5, 6, 8, 10, 11, 12, 14, 15], 0: [0, 2, 4, 5, 7, 8, 9, 10, 11, 12]}
CHOLESTEROL_LIMITS = [4.2, 5.2, 6.3, 7.4]
CHOLESTEROL = {1: [0, 1, 2, 3, 4], 0: [0, 1, 3, 4, 5]}
HDL_LIMITS = [0.9, 1.2, 1.3, np.nextafter(1.6, 2)]  # exactly 1.6 is still in the 1.3 to 1.6 band
HDL = [2, 1, 0, -1, -2]
PRESSURE_LIMITS = [120, 130, 140, 150, 160]
PRESSURE = {(1, 0): [-2, 0, 1, 2, 2, 3], (1, 1): [0, 2, 3, 4, 4, 5], (0, 0): [-3, 0, 1, 2, 4, 5], (0, 1): [-1, 2, 3, 5, 6, 7]}
SMOKER, DIABETES = {1: 4, 0: 3}, {1: 3, 0: 4}
# sex -> lowest number of points in the table, then the risk in % for each point from there up
RISK = {
    1: (-3, [0, 1.1, 1.4, 1.6, 1.9, 2.3, 2.8, 3.3, 3.9, 4.7, 5.6, 6.7, 7.9, 9.4, 11.2, 13.2, 15.6, 18.4, 21.6, 25.3, 29.4, 30]),
    0: (-2, [0, 1.0, 1.2, 1.5, 1.7, 2.0, 2.4, 2.8, 3.3, 3.9, 4.5, 5.3, 6.3, 7.3, 8.6, 10.0, 11.7, 13.7, 15.9, 18.5, 21.5, 24.8, 28.5, 30]),
}


def website_points(people: pd.DataFrame) -> np.ndarray:
    # The form takes blood pressure in whole numbers, so Tehran's averages of two readings are rounded.
    bands = pd.DataFrame({
        "age": np.searchsorted(AGE_LIMITS, people["age"], side="right"),
        "cholesterol": np.searchsorted(CHOLESTEROL_LIMITS, people["tot_chol"] / MG_DL_PER_MMOL_L, side="right"),
        "hdl": np.searchsorted(HDL_LIMITS, people["hdl"] / MG_DL_PER_MMOL_L, side="right"),
        "pressure": np.searchsorted(PRESSURE_LIMITS, np.floor(people["sys_bp"] + 0.5), side="right"),
    })
    flags = people[["sex", "bp_meds", "current_smoker", "diabetes"]].astype(int).to_numpy()
    return np.array([
        AGE[sex][band.age] + CHOLESTEROL[sex][band.cholesterol] + HDL[band.hdl] + PRESSURE[sex, treated][band.pressure]
        + SMOKER[sex] * smoker + DIABETES[sex] * diabetes
        for band, (sex, treated, smoker, diabetes) in zip(bands.itertuples(), flags)
    ])


def website_risk(people: pd.DataFrame) -> np.ndarray:
    """The 10-year percentage the website shows, from 0 to 1. It stops at 30%, shown as '> 30%'."""
    risks = []
    for points, sex in zip(website_points(people), people["sex"].astype(int)):
        lowest, table = RISK[sex]
        risks.append(table[int(np.clip(points - lowest, 0, len(table) - 1))] / 100)
    return np.array(risks)


def or_diabetes(people: pd.DataFrame, risks: np.ndarray) -> np.ndarray:
    """The same risks with everyone with diabetes lifted over the 20% line, as the website's high-risk message does."""
    return np.where(people["diabetes"] == 1, np.maximum(risks, 0.201), risks)


def website_category(people: pd.DataFrame) -> np.ndarray:
    return or_diabetes(people, website_risk(people))


CALCULATORS = {
    "MySihatPal, over 20%": website_risk,
    "MySihatPal, over 20% or diabetes": website_category,
    "Framingham formula, as published": market.calculator_risk,
}


def _scores(people: pd.DataFrame, risks: np.ndarray, website: np.ndarray) -> dict:
    outcomes = people["cvd"].to_numpy()
    return {**market._scores(outcomes, risks, website), "meets 70% / 60%": score_at_cutoff(outcomes, risks)["meets_target"]}


def _show(rows: dict[str, dict]) -> None:
    print(pd.DataFrame(rows).T.astype(float).round(3).to_string())


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--study", required=True, help="S3 File of the paper (.dta)")
    parser.add_argument("--with-earlier-disease", required=True, help="S2 File of the paper (.dta)")
    args = parser.parse_args(arguments)
    free, full = (pd.read_stata(path, convert_categoricals=False) for path in (args.study, args.with_earlier_disease))
    held_out = everyone.held_out_families(free, full)
    adults = everyone.first_phase(full, 30)
    adults = adults[market.made_for(adults)].reset_index(drop=True)

    groups = {"all adults 30-74": adults["age"] >= 30, "30-74 with high blood pressure or raised blood sugar": everyone.at_risk(adults),
              "everyone 50-74": adults["age"] >= 50}
    for label, part in groups.items():
        people = adults[part].reset_index(drop=True)
        website, category = website_risk(people), website_category(people)
        testing = people["cluster_new"].isin(held_out).to_numpy()
        test = people[testing].reset_index(drop=True)

        print(f"\n{label}, no earlier heart disease: {len(people):,} people, {int(people["cvd"].sum())} events; average of {REPEATS} repeats")
        rows = {name: _scores(people, score(people), website) for name, score in CALCULATORS.items()}
        held = {name: _scores(test, score(test), website[testing]) for name, score in CALCULATORS.items()}
        gaps = []
        for name in MODELS:
            for title, inputs in INPUT_SETS.items():
                runs = Parallel(n_jobs=-1)(delayed(overall.cross_checked)(people, seed, inputs, name) for seed in range(REPEATS))
                risks, average = _fit_and_predict(name, people[~testing], test, inputs), np.mean(runs, axis=0)
                who = f"{name}, {title}"
                rows[who] = dict(pd.DataFrame([_scores(people, run, website) for run in runs]).mean())
                rows[f"{who}, or diabetes"] = dict(pd.DataFrame([_scores(people, or_diabetes(people, run), category) for run in runs]).mean())
                held[who] = _scores(test, risks, website[testing])
                held[f"{who}, or diabetes"] = _scores(test, or_diabetes(test, risks), category[testing])
                gaps += [f"   {who} minus MySihatPal, over 20%: {market._differences(people, average, website)}",
                         f"   the same, both with the diabetes rule: {market._differences(people, or_diabetes(people, average), category)}"]
        _show(rows)
        print(*gaps, sep="\n")
        print(f"   held-out families: {len(test)} people, {int(test['cvd'].sum())} events")
        _show(held)


if __name__ == "__main__":
    main()
