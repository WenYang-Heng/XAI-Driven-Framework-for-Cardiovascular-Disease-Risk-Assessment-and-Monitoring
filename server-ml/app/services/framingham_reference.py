"""Published reference score: Framingham General CVD 10-year risk, office-based (BMI) model.

D'Agostino RB et al. General cardiovascular risk profile for use in primary care: the Framingham
Heart Study. Circulation 2008;117:743-753. Coefficients as published by the Framingham Heart Study
(framinghamheartstudy.org/fhs-risk-functions/cardiovascular-disease-10-year-risk/). The BMI model
is used because the dataset has no HDL cholesterol. It predicts all CVD, not only CHD, so it is a
reference check for the score card, not a replacement for it.
"""

import numpy as np
import pandas as pd

CITATION = "D'Agostino et al., Circulation 2008;117:743-753 (office-based BMI model)"

# sex (1 = male, 0 = female) -> coefficients, 10-year baseline survival and centring constant
COEFFICIENTS = {
    1: {"age": 3.11296, "bmi": 0.79277, "sbp_untreated": 1.85508, "sbp_treated": 1.92672,
        "smoker": 0.70953, "diabetes": 0.53160, "baseline_survival": 0.88431, "centre": 23.9388},
    0: {"age": 2.72107, "bmi": 0.51125, "sbp_untreated": 2.81291, "sbp_treated": 2.88267,
        "smoker": 0.61868, "diabetes": 0.77763, "baseline_survival": 0.94833, "centre": 26.0145},
}


def general_cvd_risk(X: pd.DataFrame) -> np.ndarray:
    """10-year general CVD risk for each row: 1 - S0 ^ exp(sum(beta * x) - centre)."""
    risks = []
    for row in X.itertuples(index=False):
        c = COEFFICIENTS[int(row.sex)]
        sbp_beta = c["sbp_treated"] if row.bp_meds == 1 else c["sbp_untreated"]
        linear = (
            c["age"] * np.log(row.age)
            + c["bmi"] * np.log(row.bmi)
            + sbp_beta * np.log(row.sys_bp)
            + c["smoker"] * row.current_smoker
            + c["diabetes"] * row.diabetes
        )
        risks.append(1 - c["baseline_survival"] ** np.exp(linear - c["centre"]))
    return np.asarray(risks)
