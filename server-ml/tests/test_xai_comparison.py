import numpy as np
import pytest
import shap
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from scripts import xai_comparison as comparison

RNG = np.random.default_rng(0)


@pytest.fixture(scope="module")
def network():
    """A small network with the same parts as the app's, trained on made-up numbers."""
    data = RNG.normal(size=(400, 4)) * [1, 5, 20, 3] + [0, 50, 120, 25]
    outcome = (data[:, 0] + (data[:, 1] - 50) / 5 * (data[:, 2] - 120) / 20 + RNG.normal(size=400) > 0).astype(int)
    classifier = MLPClassifier(hidden_layer_sizes=(16,), alpha=3, max_iter=1000, random_state=42)
    return Pipeline([("scaler", StandardScaler()), ("classifier", classifier)]).fit(data, outcome), data


def test_exact_values_of_a_weighted_sum_are_each_weight_times_the_distance_from_average():
    background = RNG.normal(size=(20, 3))
    patient, weights = np.array([1.0, 2.0, -1.0]), np.array([0.5, -2.0, 3.0])

    averages = comparison.coalition_averages(lambda rows: rows @ weights, patient, background)

    assert comparison.shapley_values(averages) == pytest.approx(weights * (patient - background.mean(axis=0)))
    assert comparison.interaction_values(averages) == pytest.approx(np.zeros((3, 3)), abs=1e-9)


def test_a_joint_effect_is_shared_equally_and_reported_as_an_interaction():
    averages = comparison.coalition_averages(lambda rows: rows[:, 0] * rows[:, 1], np.array([2.0, 3.0, 9.0]), np.zeros((1, 3)))

    assert comparison.shapley_values(averages) == pytest.approx([3, 3, 0])
    assert comparison.interaction_values(averages)[0, 1] == pytest.approx(6)
    assert comparison.interaction_values(averages)[0, 2] == pytest.approx(0)


def test_grouped_inputs_are_treated_as_one():
    averages = comparison.coalition_averages(
        lambda rows: rows[:, 0] * rows[:, 1] + rows[:, 2], np.array([2.0, 3.0, 9.0]), np.zeros((1, 3)), groups=[[0, 1], [2]],
    )

    assert comparison.shapley_values(averages) == pytest.approx([6, 9])


def test_exact_values_match_the_shap_library(network):
    model, data = network
    predict = comparison.network_risk(model)
    library = shap.explainers.Exact(predict, shap.maskers.Independent(data[:30], max_samples=30))(data[50:52])

    for row, expected in zip(data[50:52], library.values, strict=True):
        averages = comparison.coalition_averages(predict, row, data[:30])
        assert comparison.shapley_values(averages) == pytest.approx(expected, abs=1e-6)


def test_the_fast_network_gives_the_models_own_risks(network):
    model, data = network

    assert comparison.network_risk(model)(data) == pytest.approx(model.predict_proba(data)[:, 1])


def test_gradients_match_small_changes_in_each_input(network):
    model, data = network
    predict, step = comparison.network_risk(model), 1e-5
    changes = [(predict(data[:5] + step * unit) - predict(data[:5] - step * unit)) / (2 * step) for unit in np.eye(4)]

    assert comparison.network_gradient(model)(data[:5]) == pytest.approx(np.array(changes).T, abs=1e-5)


@pytest.mark.parametrize("method", [comparison.expected_gradients, comparison.deep_shap])
def test_network_methods_add_up_to_the_difference_from_the_average_risk(network, method):
    model, data = network
    predict = comparison.network_risk(model)

    values = method(model, data[60], data[:30])

    assert values.sum() == pytest.approx(predict(data[60:61])[0] - predict(data[:30]).mean(), abs=2e-3)
