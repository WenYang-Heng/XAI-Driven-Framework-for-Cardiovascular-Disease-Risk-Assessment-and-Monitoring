"""The action-plan evaluation script: rule primitives, cases, flags, cost and an offline run (no database, no AI)."""

import asyncio
import os
import sys

import pytest

from app.services import action_plan_directives, score_card, storage
from scripts import eval_action_plans as evaluation
from scripts.eval_rules import FirstItem, HasFactor, LockedKept, MaxItems, NoPillar, TextAbsent, TextMatches, failures


def plan_with(*items: dict) -> dict:
    return {"items": list(items)}


def item(factor_key: str = "blood_pressure", pillar: str = "diet", **fields) -> dict:
    return {
        "title": "Less kuah", "factor_key": factor_key, "pillar": pillar, "source": "ai", "locked": False,
        "reason": "Fictional.", "next_step": "Ask for less kuah.", "barrier_plan": "", "measure": "", "timeframe": "",
        "specific_examples": [], "goal": {"target": "Less kuah"}, **fields,
    }


# ---------- rule primitives ----------


def test_has_factor_by_key_pillar_any_and_also_covers():
    plan = plan_with(item(), item("smoking", "habits", also_covers=["alcohol"]))
    assert HasFactor("blood_pressure").check(plan) and HasFactor("blood_pressure", "Diet").check(plan)
    assert not HasFactor("blood_pressure", "habits").check(plan)
    assert HasFactor("any", "habits").check(plan) and not HasFactor("any", "exercise").check(plan)
    assert HasFactor("alcohol", "habits").check(plan)


def test_no_pillar_and_unknown_pillar():
    plan = plan_with(item(), item("smoking", "habits"))
    assert NoPillar("Exercise").check(plan) and not NoPillar("diet").check(plan)
    with pytest.raises(ValueError):
        NoPillar("sport").check(plan)


def test_text_matches_and_absent_read_every_text_field_and_the_goal():
    plan = plan_with(item(specific_examples=["Teh tarik kurang manis"]), item("activity", "exercise", goal={"target": "10-minute walk"}))
    assert TextMatches(r"teh tarik").check(plan)
    assert TextMatches(r"\bwalk", "exercise").check(plan) and not TextMatches(r"\bwalk", "diet").check(plan)
    assert TextAbsent(r"jogging").check(plan) and not TextAbsent(r"walk").check(plan)


def test_max_items_locked_kept_and_first_item():
    locked = item("blood_pressure", "habits", title="Saturday BP", source="doctor", locked=True)
    plan = plan_with(item("high_risk", "habits"), locked, item())
    assert MaxItems(3).check(plan) and not MaxItems(2).check(plan)
    assert LockedKept("Saturday BP").check(plan)
    assert not LockedKept("Saturday BP").check(plan_with(item(title="Saturday BP")))  # not locked
    assert FirstItem("high_risk").check(plan) and not FirstItem("blood_pressure").check(plan)
    assert not FirstItem("high_risk").check(plan_with())


def test_failures_lists_rule_names_only():
    plan = plan_with(item(reason="Your reading of 145/92 is high."))
    must_failed, must_not_failed = failures(plan, [NoPillar("diet"), MaxItems(6)], [TextMatches(r"145/92", label="bp value")])
    assert must_failed == ["NoPillar(diet)"] and must_not_failed == ["TextMatches(bp value)"]


# ---------- cases, flags and cost ----------


def test_there_are_31_cases_with_rules_and_the_safety_rules():
    cases = evaluation.cases()
    names = [case.name for case in cases]
    assert len(cases) == 31 and len(set(names)) == 31
    assert all(case.must for case in cases)
    assert all(rule in case.must_not for case in cases for rule in evaluation.COMMON_MUST_NOT)
    very_high = next(case for case in cases if case.name == "restricted_very_high_bp")
    assert NoPillar("Exercise") in very_high.must and FirstItem("bp_urgent") in very_high.must


def test_score_card_cases_are_scored_by_the_8_rule_card():
    cases = {case.name: case for case in evaluation.cases()}
    card_cases = [case for name, case in cases.items() if name == "score_card_assessment" or name.startswith("card_")]
    assert len(card_cases) == 5
    for case in card_cases:
        card = case.explanation["score_card"]
        assert card["card_version"] == score_card.CARD_VERSION
        assert case.risk_score is not None and case.assessment("x")["risk_score"] == case.risk_score
    # Diastolic 104 is a card line on its own (stage 2), without a hypertension diagnosis.
    stage2 = cases["card_stage2_diastolic"].explanation["score_card"]["factors"]
    assert next(f for f in stage2 if f["key"] == "blood_pressure")["applies"]
    # Under 10 a day is below the card's smoking cut-off.
    light = cases["card_light_smoker"].explanation["score_card"]["factors"]
    assert not next(f for f in light if f["key"] == "smoking")["applies"]


def test_walking_rule_ignores_walk_in_clinics():
    rule = TextAbsent(evaluation.WALKING)
    assert rule.check(plan_with(item(barrier_plan="Go to a klinik kesihatan walk-in session.")))
    assert not rule.check(plan_with(item(next_step="Take a short walk.")))


def test_select_cases_filters_and_rejects_unknown_names():
    selected = evaluation.select_cases("risk_high, medicine_yes")
    assert [case.name for _, case in selected] == ["risk_high", "medicine_yes"]
    assert selected[0][0] == 3  # keeps the case's number in the full suite
    with pytest.raises(SystemExit):
        evaluation.select_cases("no_such_case")


@pytest.mark.parametrize("argv", [["--offline", "--replay-only", "--cache-dir", "x"], ["--replay-only"], ["--max-cost-rm", "0"]])
def test_conflicting_flags_are_rejected(argv):
    with pytest.raises(SystemExit):
        evaluation.parse_args(argv)


def test_defaults_are_safe():
    args = evaluation.parse_args([])
    assert args.max_cost_rm == 10.0 and args.generator == "legacy" and args.cache_dir is None and not args.replay_only


def test_generator_flag_sets_the_environment():
    saved = dict(os.environ)  # configure_environment loads .env and removes database settings: restore everything
    try:
        evaluation.configure_environment(evaluation.parse_args(["--offline", "--generator", "slots"]))
        assert os.environ["ACTION_PLAN_GENERATOR"] == "slots" and os.environ["OPENAI_API_KEY"] == ""
        assert "DATABASE_URL" not in os.environ
    finally:
        os.environ.clear()
        os.environ.update(saved)


def test_cost_counts_cached_input_at_the_cached_price():
    price = evaluation.PRICES_USD_PER_MILLION["gpt-4.1-mini"]
    expected = ((800_000 * price["input"]) + (200_000 * price["cached_input"]) + (500_000 * price["output"])) / 1e6 * evaluation.USD_TO_MYR
    assert evaluation.cost_rm("gpt-4.1-mini", 1_000_000, 200_000, 500_000) == pytest.approx(expected)
    assert evaluation.cost_rm("gpt-4.1-mini", 0, 0, 0) == 0


# ---------- no database ----------


def test_block_databases_turns_every_switch_off_and_blocks_connections(monkeypatch):
    for module_name, module in list(sys.modules.items()):
        if module_name.startswith("app.") and module is not None:
            for name in ("database_enabled", "_supabase_enabled", "database_operation", "visit_transaction"):
                if hasattr(module, name):
                    monkeypatch.setattr(module, name, getattr(module, name))  # restored after the test
    evaluation.block_databases()
    from app.services import appointments, database

    assert storage.database_enabled() is False and storage._supabase_enabled() is False
    assert appointments.database_enabled() is False and database.database_enabled() is False
    with pytest.raises(RuntimeError, match="blocked"):
        storage.database_operation()


# ---------- an offline run through the real service ----------


@pytest.mark.parametrize("name", ["restricted_very_high_bp", "doctor_locked_item", "doctor_low_salt_low_sugar", "score_card_assessment"])
def test_offline_case_runs_and_reports(monkeypatch, name):
    # evaluate() patches these module attributes; register them so they are restored after the test.
    monkeypatch.setattr(storage, "get_patient_assessment_with_input", storage.get_patient_assessment_with_input)
    monkeypatch.setattr(action_plan_directives, "load_directive", action_plan_directives.load_directive)
    index, case = evaluation.select_cases(name)[0]
    row = asyncio.run(evaluation.evaluate(case, index, "gpt-4.1-mini"))
    assert row["generated_by"] == "rule_based"
    assert row["limit_violations"] == 0
    assert row["input_tokens"] == 0 and row["spent_rm"] == 0
    assert row["usefulness_pass_rate"] is not None
    assert {f"u_{code}_fail" for code in ("vague", "too_long")} <= set(row)
    if name == "doctor_locked_item":
        assert "LockedKept" not in row["must_failures"]
    if name == "doctor_low_salt_low_sugar":
        assert row["must_not_failed"] == 0
