"""The neural network behind the app's Tehran model, written in Keras.

    inputs (10) ──┬──> hidden layer (4 neurons, tanh) ──┐
                  └─────────────────────────────────────┴──> risk (sigmoid, 0 to 1)

Five of these networks are trained from different random starts, and the estimate is their average.

Every input can only act in its known direction: a higher HDL lowers the risk, and a higher value of anything else raises
it. HDL is turned round first, so that "higher means more risk" is true for all ten inputs. The NonNeg rule then keeps
every weight at 0 or more.

scripts/save_tehran_model.py trains the model and saves the weights. The app reads those weights and does not need
TensorFlow. Training needs the environment described in requirements-keras.txt.
"""

import math
import os

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")  # hides TensorFlow's start-up messages

import keras
import numpy as np
import pandas as pd
from keras import layers

INPUTS = ["sex", "age", "current_smoker", "bp_meds", "diabetes", "tot_chol", "hdl", "sys_bp", "glucose", "earlier_disease"]
LOWERS_RISK = ["hdl"]
HIDDEN = 4  # neurons in the hidden layer
NETWORKS = 5
PENALTY = 1.5  # L2: how strongly large weights are held back, shared over the training people
EPOCHS, BATCH, LEARNING_RATE = 500, 256, 0.02  # the lowest error on the training people among ten settings


def build_network(people: int) -> keras.Model:
    """One network. `people` is the number of training people, because Keras works with the average error per person."""
    rules = {
        "kernel_constraint": keras.constraints.NonNeg(),  # a weight can never go below 0
        "kernel_regularizer": keras.regularizers.L2(PENALTY / people),  # large weights cost extra, against overfitting
        "kernel_initializer": keras.initializers.RandomUniform(0, 0.3),  # small random start
    }
    inputs = layers.Input(shape=(len(INPUTS),))
    hidden = layers.Dense(HIDDEN, activation="tanh", **rules)(inputs)
    both = layers.Concatenate()([inputs, hidden])
    risk = layers.Dense(1, activation="sigmoid", **rules)(both)

    # The learning rate slows down to 0, so the weights have settled when training ends.
    steps = EPOCHS * math.ceil(people / BATCH)
    slowing_down = keras.optimizers.schedules.CosineDecay(LEARNING_RATE, decay_steps=steps)

    network = keras.Model(inputs, risk)
    network.compile(optimizer=keras.optimizers.Adam(slowing_down), loss="binary_crossentropy")
    return network


class TehranKeras:
    """Five networks, averaged."""

    def fit(self, people: pd.DataFrame) -> "TehranKeras":
        self.average, self.spread = people[INPUTS].mean(), people[INPUTS].std(ddof=0)
        inputs, outcomes = self.prepare(people), people["cvd"].to_numpy(dtype="float32")
        self.networks = []
        for seed in range(NETWORKS):
            keras.utils.set_random_seed(seed)  # a different start for each network, and the same result every time
            network = build_network(len(people))
            network.fit(inputs, outcomes, epochs=EPOCHS, batch_size=BATCH, verbose=0)
            self.networks.append(network)
        return self

    def prepare(self, people: pd.DataFrame) -> np.ndarray:
        """Puts every input on the same scale (average 0, spread 1) and turns HDL round."""
        scaled = (people[INPUTS] - self.average) / self.spread
        scaled[LOWERS_RISK] = -scaled[LOWERS_RISK]
        return scaled.to_numpy(dtype="float32")

    def risk(self, people: pd.DataFrame) -> np.ndarray:
        """The estimate for each person: the average of the five networks."""
        inputs = self.prepare(people)
        return np.mean([network(inputs).numpy()[:, 0] for network in self.networks], axis=0)

    def to_app_format(self) -> dict:
        """The weights as app/services/tehran_model.py reads them. HDL's weights are turned back, so they are 0 or less."""
        turn = np.where(np.isin(INPUTS, LOWERS_RISK), -1.0, 1.0)
        members = []
        for network in self.networks:
            to_hidden, hidden_bias, to_risk, bias = network.get_weights()
            direct, from_hidden = to_risk[:len(INPUTS), 0] * turn, to_risk[len(INPUTS):, 0]
            members.append(np.concatenate([direct, bias, (to_hidden * turn[:, None]).ravel(), hidden_bias, from_hidden]).tolist())
        return {"inputs": INPUTS, "hidden": HIDDEN, "center": self.average.tolist(), "spread": self.spread.tolist(), "members": members}
