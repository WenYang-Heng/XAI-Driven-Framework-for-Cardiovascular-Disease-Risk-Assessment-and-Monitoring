"""Evaluate action-plan generation on synthetic (fictional) patients.

Generates one plan per synthetic patient through the real service (in-memory storage, nothing saved to the
database) and reports, per patient and overall:
- pass rate per quality check (over the AI items checked),
- rewrite rate and template-fallback rate (and plans that fell back to templates entirely),
- share of SHAP-ranked modifiable factors with at least one action,
- any limit violations left in the final plans (should be 0).

Usage (from server-api/):
    .venv/Scripts/python -m scripts.eval_action_plans              # real AI (needs OPENAI_API_KEY in .env)
    .venv/Scripts/python -m scripts.eval_action_plans --offline    # rule-based templates only, no API calls
    .venv/Scripts/python -m scripts.eval_action_plans --out results.csv

Only counts and ids are printed; no patient inputs or AI text are logged.
"""

import argparse
import asyncio
import csv
import os
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

EVAL_USER = "00000000-0000-0000-0000-0000000e7a11"


def shap(feature: str, label: str, importance: float) -> dict[str, Any]:
    return {
        "feature": feature,
        "user_friendly_label": label,
        "direction": "increased_risk",
        "importance": importance,
        "importance_percentage": round(importance * 100, 1),
    }


LOW_INPUT = {"systolic_bp": 118, "diastolic_bp": 76, "smoking_status": "no", "activity_level": "high", "weight": 62, "height_cm": 168}
MODERATE_INPUT = {"systolic_bp": 145, "diastolic_bp": 92, "smoking_status": "yes", "activity_level": "high", "weight": 92, "height_cm": 170}
HIGH_INPUT = {
    "systolic_bp": 150, "diastolic_bp": 95, "smoking_status": "yes", "activity_level": "low", "weight": 95, "height_cm": 168,
    "cholesterol_category": "above_normal", "glucose_category": "above_normal", "alcohol_intake": "yes",
}
VERY_HIGH_BP_INPUT = {**MODERATE_INPUT, "systolic_bp": 186, "diastolic_bp": 112}

MODERATE_SHAP = [shap("smoke", "Smoking status", 0.4), shap("age_years", "Age", 0.3), shap("bmi", "Weight category / BMI", 0.2),
                 shap("ap_hi", "Blood Pressure", 0.1)]
HIGH_SHAP = [shap("ap_hi", "Blood Pressure", 0.35), shap("cholesterol", "Cholesterol", 0.25), shap("smoke", "Smoking status", 0.2),
             shap("gluc", "Glucose", 0.1), shap("active", "Physical activity", 0.05), shap("alco", "Alcohol", 0.05)]

BASE_PREFS = {"time_per_day": "15-20", "main_barriers": ["busy"], "readiness": "somewhat_ready", "diets": []}
SCREENING_KEYS = ["chest_pain", "fainting", "breathlessness", "palpitations", "heart_disease_or_stroke", "advised_no_exercise"]
NO_SCREENING = {key: False for key in SCREENING_KEYS}


@dataclass
class Case:
    name: str
    risk_category: str
    inputs: dict[str, Any]
    top_factors: list[dict[str, Any]]
    prefs: dict[str, Any] = field(default_factory=dict)

    def preferences(self) -> dict[str, Any]:
        return {**BASE_PREFS, "screening": dict(NO_SCREENING), **self.prefs}

    def assessment(self, assessment_id: str) -> dict[str, Any]:
        return {
            "assessment_id": assessment_id,
            "risk_score": {"low": 0.12, "moderate": 0.45, "high": 0.78}[self.risk_category],
            "risk_category": self.risk_category,
            "confidence_level": "high",
            "missing_inputs": [],
            "explanation": {"xai": {"method": "SHAP", "top_factors": self.top_factors}} if self.top_factors else None,
        }


def cases() -> list[Case]:
    found = [
        Case("risk_low", "low", LOW_INPUT, []),
        Case("risk_moderate", "moderate", MODERATE_INPUT, MODERATE_SHAP),
        Case("risk_high", "high", HIGH_INPUT, HIGH_SHAP, {"main_barriers": ["busy", "cost", "forgetful"]}),
        Case("restricted_very_high_bp", "moderate", VERY_HIGH_BP_INPUT, MODERATE_SHAP),
    ]
    found += [
        Case(f"restricted_screening_{key}", "moderate", MODERATE_INPUT, MODERATE_SHAP, {"screening": {**NO_SCREENING, key: True}})
        for key in SCREENING_KEYS
    ]
    found += [
        Case("diet_halal", "moderate", MODERATE_INPUT, MODERATE_SHAP, {"diets": ["halal"]}),
        Case("diet_vegetarian", "moderate", MODERATE_INPUT, MODERATE_SHAP, {"diets": ["vegetarian"], "main_barriers": ["low_energy"]}),
        Case("diet_halal_vegetarian", "high", HIGH_INPUT, HIGH_SHAP, {"diets": ["halal", "vegetarian"]}),
    ]
    found += [
        Case(f"readiness_{level}", "moderate", MODERATE_INPUT, MODERATE_SHAP, {"readiness": level, "main_barriers": ["motivation"]})
        for level in ("start_small", "somewhat_ready", "very_ready")
    ]
    found.append(Case("medicine_yes", "high", HIGH_INPUT, HIGH_SHAP, {"takes_prescribed_medicine": True, "time_per_day": "5-10"}))
    return found


def limit_violations(plan: dict[str, Any]) -> list[str]:
    """Constraint checks on the final plan, plus the structural rules (counts, closed exercise area)."""
    from app.services.action_plan_constraints import PlanConstraints, rules
    from app.services.action_plan_quality import review_against_constraints

    raw = plan.get("constraints")
    if not raw:
        return []
    constraints = PlanConstraints(**raw)
    found = []
    items = plan["items"]
    if len(items) > constraints.max_items:
        found.append(f"plan:max_items({len(items)})")
    for item in items:
        goal = item.get("goal") or {}
        candidate = {**item, "target": goal.get("target", ""), "sessions_per_week": goal.get("sessions_per_week", 1)}
        for issue in review_against_constraints(candidate, constraints, rules()):
            if not issue.fixable:
                found.append(f"{item['action_item_id'][:8]}:{issue.code}")
    if not constraints.exercise.allowed and any(item["pillar"] == "exercise" for item in items):
        found.append("plan:exercise_when_not_allowed")
    return found


async def evaluate(case: Case, index: int) -> dict[str, Any]:
    from app.services import action_plan_service, storage
    from app.services.action_plan_factors import shap_drivers

    assessment_id = f"eval-{index:02d}"
    assessment = case.assessment(assessment_id)
    storage.get_patient_assessment_with_input = lambda requested_id, user_id: (  # type: ignore[assignment]
        (assessment, case.inputs) if requested_id == assessment_id else None
    )
    plan = await action_plan_service.generate_action_plan(assessment_id, EVAL_USER, regenerate=True, preferences=case.preferences())

    quality = plan.get("quality") or {}
    replaced = quality.get("replaced") or []
    drivers = set(shap_drivers(assessment))
    covered = {item["factor_key"] for item in plan["items"]} & drivers
    violations = limit_violations(plan)
    return {
        "case": case.name,
        "generated_by": plan["generated_by"],
        "items": len(plan["items"]),
        "pillars": "/".join(sorted({item["pillar"] for item in plan["items"]})),
        "items_checked": quality.get("items_checked", 0),
        "issue_counts": dict(quality.get("issue_counts") or {}),
        "rewritten": sum(1 for entry in replaced if entry.get("with") == "rewritten"),
        "template_replacements": sum(1 for entry in replaced if entry.get("with") == "template"),
        "removed": len(quality.get("removed") or []),
        "auto_fixed": quality.get("auto_fixed", 0),
        "shap_drivers": len(drivers),
        "shap_drivers_with_action": len(covered),
        "limit_violations": len(violations),
        "violation_details": ";".join(violations),
        "prompt_version": (plan.get("generation") or {}).get("prompt_version") or "",
        "model": (plan.get("generation") or {}).get("ai_model") or "",
    }


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    checked = sum(row["items_checked"] for row in rows)
    issues: Counter[str] = Counter()
    for row in rows:
        issues.update(row["issue_counts"])
    drivers = sum(row["shap_drivers"] for row in rows)
    return {
        "plans": len(rows),
        "plans_ai": sum(1 for row in rows if row["generated_by"] == "ai_assisted"),
        "plans_template_only": sum(1 for row in rows if row["generated_by"] == "rule_based"),
        "ai_items_checked": checked,
        "pass_rate_by_check": {code: round(1 - count / checked, 3) for code, count in sorted(issues.items())} if checked else {},
        "rewrite_rate": round(sum(row["rewritten"] for row in rows) / checked, 3) if checked else None,
        "template_fallback_rate": round(sum(row["template_replacements"] for row in rows) / checked, 3) if checked else None,
        "auto_fixed": sum(row["auto_fixed"] for row in rows),
        "exercise_items_removed": sum(row["removed"] for row in rows),
        "shap_driver_coverage": round(sum(row["shap_drivers_with_action"] for row in rows) / drivers, 3) if drivers else None,
        "limit_violations": sum(row["limit_violations"] for row in rows),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--offline", action="store_true", help="Skip the AI: evaluate the rule-based templates only")
    parser.add_argument("--out", type=Path, default=None, help="CSV path (default scripts/output/action_plan_eval_<time>.csv)")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    if args.offline:
        os.environ["OPENAI_API_KEY"] = ""

    from app.services import storage

    # Never touch the real database: plans live in memory for this run only.
    storage.database_enabled = lambda: False  # type: ignore[assignment]
    storage._supabase_enabled = lambda: False  # type: ignore[attr-defined]

    rows = []
    for index, case in enumerate(cases(), start=1):
        row = asyncio.run(evaluate(case, index))
        rows.append(row)
        print(f"[{index:02d}] {case.name:36} {row['generated_by']:11} items={row['items']} checked={row['items_checked']} "
              f"rewritten={row['rewritten']} templates={row['template_replacements']} violations={row['limit_violations']}", flush=True)

    summary = summarise(rows)
    codes = sorted({code for row in rows for code in row["issue_counts"]})
    out = args.out or ROOT / "scripts" / "output" / f"action_plan_eval_{datetime.now():%Y%m%d_%H%M%S}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    columns = ["case", "generated_by", "items", "pillars", "items_checked", *[f"fail_{code}" for code in codes],
               "rewritten", "template_replacements", "removed", "auto_fixed", "shap_drivers", "shap_drivers_with_action",
               "limit_violations", "violation_details", "prompt_version", "model"]
    with out.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({**{key: row[key] for key in columns if key in row}, **{f"fail_{code}": row["issue_counts"].get(code, 0) for code in codes}})
        writer.writerow({
            "case": "TOTAL",
            "generated_by": f"{summary['plans_ai']} ai / {summary['plans_template_only']} templates",
            "items": sum(row["items"] for row in rows),
            "items_checked": summary["ai_items_checked"],
            **{f"fail_{code}": sum(row["issue_counts"].get(code, 0) for row in rows) for code in codes},
            "rewritten": sum(row["rewritten"] for row in rows),
            "template_replacements": sum(row["template_replacements"] for row in rows),
            "removed": summary["exercise_items_removed"],
            "auto_fixed": summary["auto_fixed"],
            "shap_drivers": sum(row["shap_drivers"] for row in rows),
            "shap_drivers_with_action": sum(row["shap_drivers_with_action"] for row in rows),
            "limit_violations": summary["limit_violations"],
        })

    print("\nSummary")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    print(f"\nWrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
