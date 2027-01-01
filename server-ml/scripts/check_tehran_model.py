"""Accuracy, calibration, SHAP and LIME results of the Tehran model in the app. It reads the two saved files and changes nothing.

    .venv/bin/python scripts/check_tehran_model.py        (from server-ml/, about 20 seconds)

Run it after every retraining, and copy the results to server-ml/README.md, docs/risk-percentage-validity.md and
docs/XAI_for_Neural_Network.md.

SHAP here is the app's own (it samples input combinations). With 10 inputs there are only 1,024 combinations, so the exact
values can be worked out and used as the reference for both SHAP and LIME.
"""

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy import special
from scipy.optimize import minimize
from scipy.stats import norm
from sklearn.metrics import roc_auc_score

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.services import estimate_context, risk_model, tehran_model
from scripts.xai_comparison import coalition_averages, shapley_values

HIGH_RISK = 0.20
EXPLAINED = 120
TOP = 3
BANDS = [0, 0.05, 0.10, 0.20, 0.30, 1.01]
MG_CHOLESTEROL, MG_GLUCOSE = 38.67, 18.016  # mg/dL in one mmol/L
LIMITS = {"sys_bp": 140.0, "tot_chol": 5.2 * MG_CHOLESTEROL, "glucose": 5.6 * MG_GLUCOSE}
FACTOR_OF = {"sys_bp": "blood_pressure", "tot_chol": "cholesterol", "glucose": "glucose"}
NOTICED = 0.005  # half a point: smaller effects are not counted as a direction
EXAMPLE = {"sex": 1, "age": 58, "current_smoker": 1, "bp_meds": 0, "diabetes": 0, "tot_chol": 6.0 * MG_CHOLESTEROL,
           "hdl": 1.1 * MG_CHOLESTEROL, "sys_bp": 148, "glucose": 5.8 * MG_GLUCOSE, "earlier_disease": 0}


def found_and_cleared(outcomes: np.ndarray, risks: np.ndarray) -> str:
    high = risks >= HIGH_RISK
    return (f"sensitivity {high[outcomes == 1].mean():.1%}  specificity {(~high)[outcomes == 0].mean():.1%}  "
            f"AUC {roc_auc_score(outcomes, risks):.3f}  estimate {risks.mean():.1%} / happened {outcomes.mean():.1%}")


def interval(events: int, people: int) -> tuple[float, float]:
    """95% range of a share (Wilson)."""
    z, share = norm.ppf(0.975), events / people
    middle = (share + z * z / (2 * people)) / (1 + z * z / people)
    half = z * np.sqrt(share * (1 - share) / people + z * z / (4 * people ** 2)) / (1 + z * z / people)
    return middle - half, middle + half


def calibration(outcomes: np.ndarray, risks: np.ndarray) -> dict[str, tuple[float, float, float]]:
    """Intercept (target 0) and slope (target 1), each with its 95% range. Van Calster et al. 2019."""
    score = special.logit(np.clip(risks, 1e-6, 1 - 1e-6))

    def fitted(table: np.ndarray, fixed: np.ndarray) -> tuple[float, float, float]:
        loss = lambda w: np.sum(np.logaddexp(0, fixed + table @ w) - outcomes * (fixed + table @ w))
        weights = minimize(loss, np.zeros(table.shape[1]), method="BFGS").x
        chance = special.expit(fixed + table @ weights)
        error = np.sqrt(np.linalg.inv((table * (chance * (1 - chance))[:, None]).T @ table)[-1, -1])
        return weights[-1], weights[-1] - 1.96 * error, weights[-1] + 1.96 * error

    ones = np.ones((len(score), 1))
    return {"intercept": fitted(ones, score), "slope": fitted(np.column_stack([ones, score]), np.zeros(len(score)))}


def explain(patient: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """Exact SHAP, the app's SHAP and the app's LIME for one person, and how far the app's SHAP is from adding up."""
    warnings.filterwarnings("ignore")
    model, name = tehran_model.load_model(), tehran_model.MODEL_NAME
    background = risk_model._background_sample(name).to_numpy(dtype=float)
    predict = lambda rows: model.predict_proba(pd.DataFrame(rows, columns=model.inputs))[:, 1]
    risk = float(predict(patient.to_numpy(dtype=float))[0])
    shap = risk_model._build_shap_explanation(name, model, patient, round(risk, 4))
    lime = risk_model._build_lime_explanation(name, model, patient)
    values = [np.array([item.value for item in each.contributions]) for each in (shap, lime)]
    exact = shapley_values(coalition_averages(predict, patient.to_numpy(dtype=float)[0], background))
    return exact, *values, abs(shap.base_value + values[0].sum() - risk)


def compare(values: np.ndarray, exact: np.ndarray) -> str:
    top = lambda row: set(np.argsort(-np.abs(row))[:TOP])
    matters = np.abs(exact) >= 0.01  # a point of risk or more
    return (f"same direction {(np.sign(values) == np.sign(exact))[matters].mean():.1%}  "
            f"same top {TOP} for {np.mean([top(a) == top(b) for a, b in zip(values, exact)]):.0%} of people, "
            f"{np.mean([len(top(a) & top(b)) / TOP for a, b in zip(values, exact)]):.0%} of the top {TOP} in common")


def effects_from_targets(patient: pd.DataFrame) -> tuple[float, dict[str, float]]:
    """SHAP from the same patient with smoking stopped and the three readings at their limits."""
    target = patient.assign(current_smoker=0.0, **{name: patient[name].clip(upper=limit) for name, limit in LIMITS.items()})
    factors = {"smoking": ["current_smoker"], "cholesterol": ["tot_chol"], "blood_pressure": ["sys_bp"], "glucose": ["glucose"]}
    return estimate_context.factor_effects(tehran_model.load_model(), patient, target, factors)


def effects_from_typical(patient: pd.DataFrame) -> tuple[float, dict[str, float]]:
    """What the result page shows: SHAP from people of the same age and sex."""
    row = patient.iloc[0]
    peers = estimate_context.peers_for(int(row["sex"]), int(row["age"]), tehran_model.MODEL_NAME)
    return estimate_context.factor_effects(tehran_model.load_model(), patient, peers, estimate_context.TEHRAN_FACTORS)


def misread(people: pd.DataFrame, start) -> tuple[int, int, int]:
    """People with a raised reading shown as lowering, a good reading shown as raising, and treated good pressure shown as raising."""
    lowering = raising = treated = 0
    for index in range(len(people)):
        patient = people.iloc[[index]]
        effects = start(patient)[1]
        readings = [(patient.iloc[0][name] >= limit, effects[FACTOR_OF[name]]) for name, limit in LIMITS.items()]
        lowering += any(raised and effect <= -NOTICED for raised, effect in readings)
        raising += any(not raised and effect >= NOTICED for raised, effect in readings)
        treated += patient.iloc[0]["bp_meds"] == 1 and not readings[0][0] and readings[0][1] >= NOTICED
    return lowering, raising, treated


def show_accuracy() -> None:
    model, held_out, group = tehran_model.load_model(), tehran_model.test_people(), tehran_model.at_risk_people()
    first = group[group["earlier_disease"] == 0]
    rows = {"held-out": (held_out, model.predict_proba(held_out)[:, 1])}
    rows |= {name: (people, people["unseen_risk"].to_numpy()) for name, people in {
        "cross-checked": group, "the same, no earlier disease": first, "everyone 30+": tehran_model.study_people()}.items()}
    print("1. Accuracy at the 20% line")
    for name, (people, risks) in rows.items():
        print(f"   {name} ({len(people):,}, {people['cvd'].sum()} events): {found_and_cleared(people['cvd'].to_numpy(), risks)}")


def show_calibration() -> None:
    group = tehran_model.at_risk_people().query("earlier_disease == 0")
    held_out = tehran_model.test_people().query("earlier_disease == 0")
    print("\n2. Estimate against what happened, people without earlier disease")
    for name, people, risks in (("cross-checked", group, group["unseen_risk"].to_numpy()),
                                ("held-out, saved model", held_out, tehran_model.load_model().predict_proba(held_out)[:, 1])):
        outcomes = people["cvd"].to_numpy()
        print(f"   {name} ({len(people):,}, {outcomes.sum()} events): {found_and_cleared(outcomes, risks)}")
        print("     ", "  ".join(f"{key} {value:.2f} ({low:.2f} to {high:.2f})" for key, (value, low, high) in calibration(outcomes, risks).items()))
        draws = [np.random.default_rng(seed).integers(0, len(people), len(people)) for seed in range(1000)]
        print("      AUC 95% range {:.3f} to {:.3f}".format(*np.percentile([roc_auc_score(outcomes[d], risks[d]) for d in draws], [2.5, 97.5])))
        for low, high in zip(BANDS, BANDS[1:]):
            inside = (risks >= low) & (risks < high)
            events, count = outcomes[inside].sum(), inside.sum()
            print(f"      {low:.0%} to {min(high, 1):.0%}: {count} people, estimate {risks[inside].mean():.1%}, happened {events / count:.1%} "
                  "({:.1%} to {:.1%})".format(*interval(events, count)))
    parts = {"women": group["sex"] == 0, "men": group["sex"] == 1, "under 50": group["age"] < 50, "50-59": group["age"].between(50, 59),
             "60 or over": group["age"] >= 60, "diabetes": group["diabetes"] == 1, "no diabetes": group["diabetes"] == 0}
    print("   ", ", ".join(f"{name} {group.loc[part, 'unseen_risk'].mean():.1%} / {group.loc[part, 'cvd'].mean():.1%}" for name, part in parts.items()))


def show_explanations() -> None:
    model = tehran_model.load_model()
    people = tehran_model.test_people()[model.inputs].astype(float)
    some = people.sample(EXPLAINED, random_state=42)
    exact, shap, lime, gaps = map(np.array, zip(*Parallel(n_jobs=6)(delayed(explain)(some.iloc[[row]]) for row in range(EXPLAINED))))
    print(f"\n3. SHAP and LIME against exact SHAP ({EXPLAINED} held-out people)")
    print(f"   SHAP: {compare(shap, exact)}  largest error {100 * np.abs(shap - exact).max():.3f} points, adds up within {100 * gaps.max():.3f}")
    print(f"   LIME: {compare(lime, exact)}")
    size = pd.Series(100 * np.abs(exact).mean(axis=0), model.inputs).sort_values(ascending=False)
    print("   Average size in points:", ", ".join(f"{name} {value:.1f}" for name, value in size.items()))

    first = people[(people["earlier_disease"] == 0) & people["age"].between(30, 79)]
    treated = int(((first["bp_meds"] == 1) & (first["sys_bp"] < LIMITS["sys_bp"])).sum())
    print(f"\n4. Where the chart starts ({len(first)} held-out people, no earlier disease)")
    for name, start in (("a typical person (in the app)", effects_from_typical), ("the patient's own targets", effects_from_targets)):
        lowering, raising, on_medicine = misread(first, start)
        print(f"   {name}: raised reading shown as lowering {lowering}, good reading shown as raising {raising}, "
              f"treated and under 140 shown as raising {on_medicine} of {treated}")

    patient = pd.DataFrame([EXAMPLE])[model.inputs].astype(float)
    each = lambda table: np.array([model_risk[:, 1] for model_risk in _each_network(table)])
    base, effects = effects_from_targets(patient)
    print(f"\n5. The example man: {model.predict_proba(patient)[0, 1]:.1%}, {each(patient).min():.1%} to {each(patient).max():.1%} across the five networks")
    print(f"   at his limits {base:.1%};", ", ".join(f"{name} {100 * value:+.1f}" for name, value in effects.items()))
    changes = {"130 mmHg": {"sys_bp": 130.0}, "not smoking": {"current_smoker": 0.0}, "both": {"sys_bp": 130.0, "current_smoker": 0.0}}
    print("  ", ", ".join(f"{name} {model.predict_proba(patient.assign(**change))[0, 1]:.1%}" for name, change in changes.items()))
    spread = each(first)
    print(f"   Range across the five networks, all {len(first)}: average {100 * np.ptp(spread, axis=0).mean():.1f} points, largest "
          f"{100 * np.ptp(spread, axis=0).max():.1f}; both sides of 20% for {((spread >= HIGH_RISK).any(axis=0) & (spread < HIGH_RISK).any(axis=0)).mean():.0%}")


def _each_network(people: pd.DataFrame) -> list[np.ndarray]:
    """The estimate of each of the five networks on its own."""
    model = tehran_model.load_model()
    saved = {"inputs": model.inputs, "hidden": model._hidden, "center": model._center, "spread": model._spread}
    return [tehran_model.TehranNetwork({**saved, "members": [weights]}).predict_proba(people) for weights in model._members]


if __name__ == "__main__":
    show_accuracy()
    show_calibration()
    show_explanations()
