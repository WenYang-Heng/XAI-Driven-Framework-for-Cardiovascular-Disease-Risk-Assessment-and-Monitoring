"""Experiment: which explanation methods work for the neural network trained on the Tehran study?

Usage (from server-ml/):
    python scripts/xai_comparison.py --study data/raw/tlgs/pone.0167623.s003.dta

The model is the one chosen in scripts/tlgs_experiment.py: people aged 40 or over with raised blood sugar, 13 inputs.
With 13 inputs there are only 8,192 combinations, so SHAP values can be worked out exactly. They are the reference
that the faster methods are compared with.

The people explained come from the held-out families. Their outcomes are not used, and nothing is chosen from them.
Explanations describe the model, not what causes disease. Nothing is saved and the running service is not touched.
"""

import argparse
import sys
import time
import warnings
from collections.abc import Callable
from itertools import combinations
from math import factorial
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy import special
from scipy.stats import spearmanr
from sklearn.pipeline import Pipeline

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.services import risk_model
from scripts import tlgs_experiment as study

INPUTS = study.INPUT_SETS["app and HDL"]
BINARY = ["sex", "current_smoker", "bp_meds", "prevalent_hyp", "diabetes"]
GROUPS = {
    "age": ["age"], "sex": ["sex"], "smoking": ["current_smoker"],
    "blood pressure": ["sys_bp", "dia_bp", "prevalent_hyp", "bp_meds"], "blood sugar": ["glucose", "diabetes"],
    "cholesterol": ["tot_chol", "hdl"], "BMI": ["bmi"], "heart rate": ["heart_rate"],
}
PEOPLE = 100
BACKGROUND = 100  # the same size as the app's reference sample
RETRAINED = 20
TOP = 3


def _logit(model: Pipeline, scaled: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The hidden layer before ReLU, and the output before the sigmoid."""
    network = model.named_steps["classifier"]
    hidden = scaled @ network.coefs_[0] + network.intercepts_[0]
    return hidden, (np.maximum(hidden, 0) @ network.coefs_[1] + network.intercepts_[1])[:, 0]


def _scale(model: Pipeline, rows: np.ndarray) -> np.ndarray:
    scaler = model.named_steps["scaler"]
    return (np.asarray(rows, dtype=float) - scaler.mean_) / scaler.scale_


def network_risk(model: Pipeline) -> Callable[[np.ndarray], np.ndarray]:
    """The model's own predicted risk, worked out from its weights so that many rows are quick."""
    return lambda rows: special.expit(_logit(model, _scale(model, rows))[1])


def network_gradient(model: Pipeline) -> Callable[[np.ndarray], np.ndarray]:
    """How fast the risk changes with each input, in the input's own units."""
    first, last = model.named_steps["classifier"].coefs_

    def gradient(rows: np.ndarray) -> np.ndarray:
        hidden, logit = _logit(model, _scale(model, rows))
        risk = special.expit(logit)
        return (risk * (1 - risk))[:, None] * (((hidden > 0) * last[:, 0]) @ first.T) / model.named_steps["scaler"].scale_

    return gradient


def coalition_averages(
    predict: Callable[[np.ndarray], np.ndarray], patient: np.ndarray, background: np.ndarray,
    groups: list[list[int]] | None = None,
) -> np.ndarray:
    """Average risk for every combination of the patient's own values, the rest taken from the background people.

    Position 5 (binary 101) is the combination that has the patient's first and third inputs.
    """
    groups = groups or [[column] for column in range(len(patient))]
    averages = np.empty(2 ** len(groups))
    for part in np.array_split(np.arange(len(averages)), max(1, len(averages) // 1024)):
        own = np.zeros((len(part), len(patient)), dtype=bool)
        for player, columns in enumerate(groups):
            own[:, columns] = ((part >> player) & 1).astype(bool)[:, None]
        rows = np.where(own[:, None, :], patient, background[None])
        averages[part] = predict(rows.reshape(-1, len(patient))).reshape(len(part), -1).mean(axis=1)
    return averages


def _sizes(averages: np.ndarray) -> tuple[int, np.ndarray, np.ndarray]:
    players, masks = int(np.log2(len(averages))), np.arange(len(averages))
    return players, masks, sum((masks >> player) & 1 for player in range(players))


def shapley_values(averages: np.ndarray) -> np.ndarray:
    """Exact Shapley values. They add up to the patient's risk minus the background's average risk."""
    players, masks, sizes = _sizes(averages)
    weights = np.array([factorial(size) * factorial(players - size - 1) / factorial(players) for size in range(players)])
    values = []
    for player in range(players):
        without = masks[(masks >> player) & 1 == 0]
        values.append(weights[sizes[without]] @ (averages[without | (1 << player)] - averages[without]))
    return np.array(values)


def interaction_values(averages: np.ndarray) -> np.ndarray:
    """Exact Shapley interaction index: how much more two inputs change the risk together than separately."""
    players, masks, sizes = _sizes(averages)
    weights = np.array([factorial(size) * factorial(players - size - 2) / factorial(players - 1) for size in range(players - 1)])
    values = np.zeros((players, players))
    for first, second in combinations(range(players), 2):
        one, two = 1 << first, 1 << second
        without = masks[masks & (one | two) == 0]
        joint = averages[without | one | two] - averages[without | one] - averages[without | two] + averages[without]
        values[first, second] = values[second, first] = weights[sizes[without]] @ joint
    return values


def expected_gradients(model: Pipeline, patient: np.ndarray, background: np.ndarray, steps: int = 50) -> np.ndarray:
    """Erion et al. 2021: integrated gradients averaged over the background people, not one chosen starting point."""
    shares = (np.arange(steps) + 0.5) / steps
    paths = background[None] + shares[:, None, None] * (patient - background)[None]
    gradients = network_gradient(model)(paths.reshape(-1, len(patient))).reshape(paths.shape).mean(axis=0)
    return ((patient - background) * gradients).mean(axis=0)


def integrated_gradients(model: Pipeline, patient: np.ndarray, background: np.ndarray) -> np.ndarray:
    """The original version, starting from the average person."""
    return expected_gradients(model, patient, background.mean(axis=0, keepdims=True), steps=200)


def deep_shap(model: Pipeline, patient: np.ndarray, background: np.ndarray) -> np.ndarray:
    """DeepSHAP: passes the difference from each background person back through the network (DeepLIFT rescale rule)."""
    first, last = model.named_steps["classifier"].coefs_
    own, others = _scale(model, patient[None]), _scale(model, background)
    (own_hidden, own_logit), (hidden, logit) = _logit(model, own), _logit(model, others)

    def slope(change: np.ndarray, distance: np.ndarray, at_zero: np.ndarray) -> np.ndarray:
        near = np.abs(distance) < 1e-9
        return np.where(near, at_zero, change / np.where(near, 1, distance))

    relu = slope(np.maximum(own_hidden, 0) - np.maximum(hidden, 0), own_hidden - hidden, (hidden > 0).astype(float))
    sigmoid = slope(special.expit(own_logit) - special.expit(logit), own_logit - logit, special.expit(logit) * (1 - special.expit(logit)))
    return ((own - others) * ((relu * last[:, 0] * sigmoid[:, None]) @ first.T)).mean(axis=0)


def kernel_shap(model: Pipeline, patient: np.ndarray, background: np.ndarray, seed: int = 42) -> np.ndarray:
    """The app's own settings (see risk_model._kernel_shap_values)."""
    import shap

    np.random.seed(seed)  # SHAP 0.46 draws from numpy's shared generator
    explainer = shap.KernelExplainer(network_risk(model), background)
    return explainer.shap_values(patient, nsamples=risk_model.LOCAL_SHAP_NSAMPLES, l1_reg=False, silent=True)


def lime_weights(model: Pipeline, patient: np.ndarray, background: np.ndarray, seed: int = 42) -> np.ndarray:
    """The app's own settings (see risk_model._lime_explainer). Weights are not shares of the risk."""
    from lime.lime_tabular import LimeTabularExplainer

    predict = network_risk(model)
    explainer = LimeTabularExplainer(
        background, feature_names=INPUTS, categorical_features=[INPUTS.index(name) for name in BINARY],
        mode="classification", discretize_continuous=True, random_state=seed,
    )
    explanation = explainer.explain_instance(
        patient, lambda rows: np.column_stack([1 - predict(rows), predict(rows)]), num_features=len(patient), labels=(1,),
    )
    weights = dict(explanation.local_exp[1])
    return np.array([weights[column] for column in range(len(patient))])


METHODS = {
    "KernelSHAP (the app now)": kernel_shap, "DeepSHAP": deep_shap, "expected gradients": expected_gradients,
    "integrated gradients, average person": integrated_gradients, "LIME (the app now)": lime_weights,
}


def _top(values: np.ndarray) -> set[int]:
    return set(np.argsort(-np.abs(values))[:TOP])


def _agreement(values: np.ndarray, other: np.ndarray) -> tuple[float, float]:
    """Rank agreement of the sizes (1 is identical), and the share of the top inputs in common."""
    return spearmanr(np.abs(values), np.abs(other)).statistic, len(_top(values) & _top(other)) / TOP


def _change_without(averages: np.ndarray, columns: set[int]) -> float:
    """How far the risk moves once the patient's own values for these inputs are replaced by other people's."""
    everything = len(averages) - 1
    return abs(averages[everything] - averages[everything & ~sum(1 << int(column) for column in columns)])


def _exact_for(model: Pipeline, people: np.ndarray, background: np.ndarray, groups=None) -> list[np.ndarray]:
    return Parallel(n_jobs=-1)(delayed(_averages)(model, person, background, groups) for person in people)


def _averages(model: Pipeline, person: np.ndarray, background: np.ndarray, groups=None) -> np.ndarray:
    return coalition_averages(network_risk(model), person, background, groups)


def _fit(train: pd.DataFrame, seed: int = 42) -> Pipeline:
    model = risk_model._build_model("neural_network")
    model.set_params(classifier__random_state=seed)
    return model.fit(train[INPUTS], train["cvd"])


def _retrained(train: pd.DataFrame, kind: str, seed: int) -> Pipeline:
    """The same settings with another random start, or on families drawn again with replacement."""
    if kind == "another random start":
        return _fit(train, seed)
    families = train["cluster_new"].unique()
    rows = train.groupby("cluster_new").indices
    drawn = np.random.default_rng(seed).choice(families, len(families))
    return _fit(train.iloc[np.concatenate([rows[family] for family in drawn])])


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--study", required=True, help="S3 File of the paper (.dta)")
    args = parser.parse_args(arguments)
    warnings.filterwarnings("ignore")

    data = pd.read_stata(args.study, convert_categoricals=False)
    everyone = study.build_cohort(data)
    everyone = everyone[(everyone["age"] >= 40) & study.risk_groups(everyone)["raised blood sugar"]]
    in_test = everyone["cluster_new"].isin(study.held_out_families(data))
    train, model = everyone[~in_test], _fit(everyone[~in_test])
    background = train[INPUTS].sample(BACKGROUND, random_state=42).to_numpy()
    people = everyone.loc[in_test, INPUTS].sample(PEOPLE, random_state=42).to_numpy()
    predict = network_risk(model)
    assert np.allclose(predict(people), model.predict_proba(pd.DataFrame(people, columns=INPUTS))[:, 1])

    print(f"1. Exact SHAP values: {len(train):,} training people, {PEOPLE} others explained, {2 ** len(INPUTS):,} combinations")
    start = time.perf_counter()
    _averages(model, people[0], background)
    exact_seconds = time.perf_counter() - start
    averages = _exact_for(model, people, background)
    exact = np.array([shapley_values(each) for each in averages])
    print(f"   {exact_seconds:.2f} s for one person; average background risk {averages[0][0]:.1%}")
    print(pd.DataFrame({"input": INPUTS, "average size (points of risk)": 100 * np.abs(exact).mean(axis=0)})
          .sort_values("average size (points of risk)", ascending=False).round(2).to_string(index=False))

    print(f"\n2. Each method against the exact values. 'Top {TOP}' are the inputs with the largest values")
    rows = []
    subsets = [set(chosen) for chosen in combinations(range(len(INPUTS)), TOP)]
    for name, method in {"exact SHAP": None, **METHODS}.items():
        start = time.perf_counter()
        values = exact if method is None else np.array([method(model, person, background) for person in people])
        seconds = exact_seconds if method is None else (time.perf_counter() - start) / PEOPLE
        agreement = np.array([_agreement(*pair) for pair in zip(values, exact, strict=True)])
        matters = np.abs(exact) >= 0.01  # a point of risk or more
        errors = 100 * np.abs(values - exact)
        rows.append({
            "method": name, "average error": "-" if method is lime_weights else f"{errors.mean():.3f}",
            "largest error": "-" if method is lime_weights else f"{errors.max():.2f}",
            "rank agreement": f"{agreement[:, 0].mean():.3f}", f"top {TOP} shared": f"{agreement[:, 1].mean():.0%}",
            "same direction": f"{(np.sign(values) == np.sign(exact))[matters].mean():.1%}",
            f"change without top {TOP}": f"{100 * np.mean([_change_without(a, _top(v)) for a, v in zip(averages, values)]):.1f}",
            "ms": f"{1000 * seconds:.2f}",
        })
    print(pd.DataFrame(rows).to_string(index=False))
    any_three = 100 * np.mean([[_change_without(each, subset) for subset in subsets] for each in averages])
    print(f"   Errors and changes are in points of risk. Without any {TOP} inputs, on average: {any_three:.1f}")

    print("\n3. The same person explained 5 times with other random numbers")
    for name in ("KernelSHAP (the app now)", "LIME (the app now)"):
        runs = np.array([[METHODS[name](model, person, background, seed=seed) for person in people[:30]] for seed in range(5)])
        pairs = [_agreement(runs[a, p], runs[b, p]) for a, b in combinations(range(5), 2) for p in range(30)]
        print(f"   {name}: rank agreement {np.mean(pairs, axis=0)[0]:.3f}, top {TOP} shared {np.mean(pairs, axis=0)[1]:.0%}")

    print(f"\n4. The network trained again {RETRAINED} times: do exact explanations stay the same? ({PEOPLE // 2} people)")
    some, risk = people[:PEOPLE // 2], predict(people[:PEOPLE // 2])
    own_groups = [[INPUTS.index(name) for name in names] for names in GROUPS.values()]
    grouped = np.array([shapley_values(each) for each in _exact_for(model, some, background, own_groups)])
    for kind in ("another random start", "other families"):
        models = Parallel(n_jobs=-1)(delayed(_retrained)(train, kind, seed) for seed in range(RETRAINED))
        single, group, moved, crossed = [], [], [], []
        for other in models:
            again = [shapley_values(each) for each in _exact_for(other, some, background)]
            again_grouped = [shapley_values(each) for each in _exact_for(other, some, background, own_groups)]
            single += [_agreement(*pair) for pair in zip(again, exact, strict=False)]
            group += [_agreement(*pair) for pair in zip(again_grouped, grouped, strict=True)]
            other_risk = network_risk(other)(some)
            moved.append(np.abs(other_risk - risk).mean())
            crossed.append(((other_risk >= study.CUTOFF) != (risk >= study.CUTOFF)).mean())
        print(f"   {kind}: 13 inputs {np.mean(single, axis=0)[0]:.2f} rank agreement, {np.mean(single, axis=0)[1]:.0%} top {TOP} shared; "
              f"8 groups {np.mean(group, axis=0)[0]:.2f}, {np.mean(group, axis=0)[1]:.0%}; "
              f"risk moves {100 * np.mean(moved):.1f} points, {np.mean(crossed):.0%} cross {study.CUTOFF:.0%}")

    print("\n5. Related inputs explained as one (exact, average size in points of risk)")
    print(pd.DataFrame({"group": list(GROUPS), "average size": 100 * np.abs(grouped).mean(axis=0)})
          .sort_values("average size", ascending=False).round(2).to_string(index=False))

    print("\n6. Pairs that act together (exact, average size in points of risk)")
    pairs = np.mean([np.abs(interaction_values(each)) for each in averages], axis=0)
    ranked = sorted(combinations(range(len(INPUTS)), 2), key=lambda pair: -pairs[pair])[:5]
    print("\n".join(f"   {INPUTS[a]} and {INPUTS[b]}: {100 * pairs[a, b]:.2f}" for a, b in ranked))

    print("\n7. Raising one input by a standard deviation: does the risk go the way its SHAP value points?")
    checks = []
    for column, name in enumerate(INPUTS):
        if name in BINARY:
            continue
        raised = people.copy()
        raised[:, column] += train[name].std()
        rises, positive = predict(raised) > predict(people), exact[:, column] > 0
        checks.append({"input": name, "raised by": f"{train[name].std():.1f}", "risk rises for": f"{rises.mean():.0%}",
                       "positive SHAP but risk falls": f"{(positive & ~rises).sum()}/{positive.sum()}",
                       "negative SHAP but risk rises": f"{(~positive & rises).sum()}/{(~positive).sum()}"})
    print(pd.DataFrame(checks).to_string(index=False))


if __name__ == "__main__":
    main()
