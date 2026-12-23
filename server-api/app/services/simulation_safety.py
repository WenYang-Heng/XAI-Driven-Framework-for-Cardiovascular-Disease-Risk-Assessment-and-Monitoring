"""Safety and realism checks for what-if simulator scenarios.

The simulator lets patients explore any value the model accepts, including ones that
are unsafe as targets (e.g. very low blood pressure) or unrealistic to reach. These
rules flag such scenarios so the projected estimate is not read as a goal.

Thresholds are deliberately conservative screening cut-offs, not clinical advice:
- Low blood pressure: below 90/60 mmHg (commonly used hypotension cut-off).
- Very high blood pressure: 180/120 mmHg or above (hypertensive crisis range).
- Underweight: BMI below 18.5 (WHO classification).
- Large weight loss: more than 10% of current body weight.
- Large blood pressure drop: systolic more than 40 mmHg below the current reading.
- Many changes at once: four or more factors changed together, counting habits the score does
  not use (activity, alcohol): they are still changes to keep up.
"""

from app.models import PatientAssessmentRequest, PatientSimulationResponse, PatientSimulationWarning


LOW_SYSTOLIC = 90
LOW_DIASTOLIC = 60
CRISIS_SYSTOLIC = 180
CRISIS_DIASTOLIC = 120
UNDERWEIGHT_BMI = 18.5
LARGE_WEIGHT_LOSS_SHARE = 0.10
LARGE_SYSTOLIC_DROP = 40
MANY_CHANGES = 4


def assess_scenario(
    baseline: PatientAssessmentRequest,
    scenario: PatientAssessmentRequest,
    result: PatientSimulationResponse,
) -> list[PatientSimulationWarning]:
    warnings: list[PatientSimulationWarning] = []
    warnings += _blood_pressure_warnings(baseline, scenario)
    warnings += _weight_warnings(baseline, scenario)

    changed = len(result.changes) + len(result.unscored_changes)
    if changed >= MANY_CHANGES:
        warnings.append(
            PatientSimulationWarning(
                code="many_changes",
                severity="caution",
                title="A lot to change at once",
                message=(
                    f"This scenario changes {changed} things together. Many changes at once can be hard "
                    "to keep up; starting with the one or two with the biggest effect is often more realistic."
                ),
            )
        )

    for change in result.changes:
        if change.risk_change_alone > 0:
            warnings.append(
                PatientSimulationWarning(
                    code="raises_risk",
                    lever=change.lever,
                    severity="info",
                    title=f"{change.label} change raises the estimate",
                    message=f"Changing {change.label.lower()} from {change.from_value} to {change.to_value} raises the estimated risk.",
                )
            )

    order = {"danger": 0, "caution": 1, "info": 2}
    return sorted(warnings, key=lambda warning: order[warning.severity])


def _blood_pressure_warnings(
    baseline: PatientAssessmentRequest,
    scenario: PatientAssessmentRequest,
) -> list[PatientSimulationWarning]:
    systolic, diastolic = scenario.systolic_bp, scenario.diastolic_bp
    if systolic is None:
        return []
    warnings = []
    if systolic < LOW_SYSTOLIC or (diastolic is not None and diastolic < LOW_DIASTOLIC):
        warnings.append(
            PatientSimulationWarning(
                code="bp_too_low",
                lever="blood_pressure",
                severity="danger",
                title="Below a safe blood pressure range",
                message=(
                    f"Readings below {LOW_SYSTOLIC}/{LOW_DIASTOLIC} mmHg count as low blood pressure, which can cause "
                    "dizziness or fainting. This is not a target to aim for."
                ),
            )
        )
    if systolic >= CRISIS_SYSTOLIC or (diastolic is not None and diastolic >= CRISIS_DIASTOLIC):
        warnings.append(
            PatientSimulationWarning(
                code="bp_very_high",
                lever="blood_pressure",
                severity="danger",
                title="Very high blood pressure",
                message=(
                    f"Readings of {CRISIS_SYSTOLIC}/{CRISIS_DIASTOLIC} mmHg or above can need urgent medical attention. "
                    "If you get a real reading like this, contact a healthcare professional."
                ),
            )
        )
    if baseline.systolic_bp is not None and baseline.systolic_bp - systolic > LARGE_SYSTOLIC_DROP:
        warnings.append(
            PatientSimulationWarning(
                code="bp_large_drop",
                lever="blood_pressure",
                severity="caution",
                title="Large blood pressure drop",
                message=(
                    f"Lowering systolic pressure by more than {LARGE_SYSTOLIC_DROP} mmHg is a big change. "
                    "Plan blood pressure targets with a healthcare professional."
                ),
            )
        )
    return warnings


def _weight_warnings(
    baseline: PatientAssessmentRequest,
    scenario: PatientAssessmentRequest,
) -> list[PatientSimulationWarning]:
    if scenario.weight is None:
        return []
    warnings = []
    if scenario.height_cm:
        bmi = scenario.weight / (scenario.height_cm / 100) ** 2
        if bmi < UNDERWEIGHT_BMI:
            warnings.append(
                PatientSimulationWarning(
                    code="underweight",
                    lever="weight",
                    severity="danger",
                    title="Underweight range",
                    message=(
                        f"A BMI of {bmi:.1f} is below {UNDERWEIGHT_BMI}, which is classed as underweight and carries its "
                        "own health risks. A healthy weight range is a better target than the lowest weight."
                    ),
                )
            )
    if baseline.weight:
        loss = baseline.weight - scenario.weight
        if loss > baseline.weight * LARGE_WEIGHT_LOSS_SHARE:
            warnings.append(
                PatientSimulationWarning(
                    code="weight_large_loss",
                    lever="weight",
                    severity="caution",
                    title="Large weight change",
                    message=(
                        f"Losing {loss:g} kg is more than {LARGE_WEIGHT_LOSS_SHARE:.0%} of your current weight. "
                        "A gradual 5–10% loss is a common, realistic goal; plan larger changes with a healthcare professional."
                    ),
                )
            )
    return warnings
