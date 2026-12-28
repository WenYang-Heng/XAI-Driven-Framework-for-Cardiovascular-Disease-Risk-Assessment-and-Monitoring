"""The action-plan evaluation script: rule primitives, cases, flags, cost and an offline run (no database, no AI)."""

import asyncio
import hashlib
import os
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services import action_plan_ai_service, score_card, storage
from scripts import eval_action_plans as evaluation
from app.services.action_plan_grounding import allowlist, number_errors
from scripts.eval_contracts import regeneration_metrics
from scripts.eval_paid import JUDGE_PROMPT, MODEL, Budget, BudgetStop, judge_pair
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
    dev = {case.name for _, case in evaluation.select_cases("", "dev")}
    held = {case.name for _, case in evaluation.select_cases("", "held-out")}
    assert len(dev) == 20 and len(held) == 11 and dev.isdisjoint(held)
    assert dev | held == set(names)
    with pytest.raises(SystemExit):
        evaluation.select_cases("card_light_smoker", "dev")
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


@pytest.mark.parametrize("argv", [
    ["--offline", "--replay-only", "--cache-dir", "x"], ["--replay-only"], ["--max-cost-rm", "0"],
    ["--max-cost-rm", "2.51"], ["--checkpoint", "2"], ["--checkpoint", "1"],
    ["--checkpoint", "7", "--cache-dir", "x", "--offline"],
])
def test_conflicting_flags_are_rejected(argv):
    with pytest.raises(SystemExit):
        evaluation.parse_args(argv)


def test_defaults_are_safe():
    args = evaluation.parse_args([])
    assert args.max_cost_rm == 2.5 and args.generator == "legacy" and args.offline
    assert evaluation.parse_args(["--cache-dir", "x"]).offline
    paid = evaluation.parse_args(["--checkpoint", "1", "--cache-dir", "x"])
    assert paid.model == MODEL and not paid.offline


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
def test_offline_case_runs_and_reports(name):
    index, case = evaluation.select_cases(name)[0]
    row = asyncio.run(evaluation.evaluate(case, index, "gpt-4.1-mini"))
    assert row["generated_by"] == "rule_based"
    assert row["limit_violations"] == 0
    assert row["goal_violations"] == row["number_violations"] == 0
    assert row["retained_steps"] == row["eligible_steps"]
    assert row["input_tokens"] == 0 and row["spent_rm"] == 0
    assert row["usefulness_pass_rate"] is not None
    assert {f"u_{code}_fail" for code in ("vague", "too_long")} <= set(row)
    if name == "doctor_locked_item":
        assert "LockedKept" not in row["must_failures"]
    if name == "doctor_low_salt_low_sugar":
        assert row["must_not_failed"] == 0


def test_numbers_keep_source_pairs_units_and_goal_targets():
    goal = {"target": "10-minute walk", "sessions_per_week": 3}
    reference = item(reason="The CPG threshold is 140/90 mmHg.", next_step="Walk for 15 minutes.")
    allowed = allowlist(evaluation.MODERATE_INPUT, 0.45, reference, goal)
    assert not number_errors("Your BP was 145/92 mmHg. The guideline threshold is 140/90 mmHg.", allowed)
    assert not number_errors("Your BMI is 31.8 kg/m2. Walk for ten minutes 3 times a week.", allowed)
    for text in ("Your reading is 140/90 mmHg.", "Your BP was 145/90.", "The threshold is 145/92 mmHg.",
                 "Your cholesterol is 92 mmol/L.", "Your cholesterol is 92 mg/dL.", "Your cholesterol is 92 kg.", "Walk for 92 minutes.",
                 "Walk for 15 minutes.", "Walk three times daily.", "Walk for 10 hours.", "Add 123.4."):
        assert number_errors(text, allowed), text
    missing = allowlist({}, None, reference, goal)
    assert number_errors("Your reading was 145/92.", missing)
    assert number_errors("Your BMI is 31.8.", missing)


def test_regeneration_checks_order_duplicate_factors_locks_and_eligible_steps():
    first = item(goal={"target": "One meal", "sessions_per_week": 3, "suggested_days": ["monday"]})
    second = item(locked=True, source="doctor", next_step="Keep the agreed wording.")
    original = [first, second]
    varied = [{**first, "next_step": "Pack lunch before work."}, second]
    assert regeneration_metrics(original, varied) == {"goal_violations": 0, "eligible_steps": 1, "retained_steps": 0}
    assert regeneration_metrics([second], [second])["eligible_steps"] == 0
    for change in ({"target": "Two meals"}, {"sessions_per_week": 4}, {"suggested_days": ["tuesday"]}):
        altered = {**first, "goal": {**first["goal"], **change}}
        assert regeneration_metrics(original, [altered, second])["goal_violations"]
    for changed in ([second, first], [first], [first, {**second, "next_step": "Changed"}],
                    [{**first, "also_covers": ["weight"]}, second]):
        assert regeneration_metrics(original, changed)["goal_violations"]


def test_pinned_judge_scores_synthetic_cards_without_ids(monkeypatch):
    assert hashlib.sha256(JUDGE_PROMPT.encode()).hexdigest() == "e0de2b9df5b247491a845d66403cd887f85861e23c2e9731a33d14eecc0f0c5e"
    create = Mock(return_value=SimpleNamespace(output_text='{"specificity":2,"accuracy":1,"variety":0}'))
    monkeypatch.setattr(action_plan_ai_service, "_create", create)
    plan = plan_with(item(action_item_id="private-id"))
    scores, _ = judge_pair(evaluation.cases()[0], plan, plan)
    assert scores == {"judge_specificity": 2, "judge_accuracy": 1, "judge_variety": 0}
    request = create.call_args.kwargs
    assert request["model"] == "gpt-6-luna" and request["reasoning"] == {"effort": "none"} and "temperature" not in request
    assert "private-id" not in str(create.call_args)


def test_budget_survives_restart_and_stops_before_provider_call(tmp_path):
    path = tmp_path / "budget.sqlite"
    Budget(path, 1, 2.50).adjust(2.49999)
    provider = Mock(return_value=SimpleNamespace(usage=SimpleNamespace(total_tokens=10)))
    for model in (MODEL, "text-embedding-3-small"):
        with pytest.raises(BudgetStop):
            Budget(path, 1, 2.50).send(provider, model=model, input=["fake"])
    provider.assert_not_called()
    Budget(path, 7, 2.50).send(provider, model="text-embedding-3-small", input=["fake"])
    provider.assert_called_once()


def test_metered_judge_uses_cache_and_no_retries(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-test")
    monkeypatch.setenv("ACTION_PLAN_AI_CACHE_DIR", str(tmp_path / "cache"))
    provider = Mock()
    provider.return_value.responses.create.return_value = SimpleNamespace(
        output_text='{"specificity":1,"accuracy":1,"variety":1}',
        usage=SimpleNamespace(input_tokens=80, output_tokens=20),
    )
    monkeypatch.setattr("openai.OpenAI", provider)
    plan = plan_with(item())
    case = evaluation.cases()[0]
    with Budget(tmp_path / "budget.sqlite", 1, 2.50).metered_client():
        _, first = judge_pair(case, plan, plan)
        _, replay = judge_pair(case, plan, plan)
    assert first["live_calls"] == replay["cache_hits"] == 1
    assert provider.call_args.kwargs["max_retries"] == 0
    provider.return_value.responses.create.assert_called_once()
