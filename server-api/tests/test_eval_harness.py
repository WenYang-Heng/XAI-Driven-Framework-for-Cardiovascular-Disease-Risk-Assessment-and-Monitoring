"""Commit 7 (free part): the evaluation measures first plans and "New plan" separately, and counts what really happened.

The OpenAI package is replaced by a fake (a legacy rewrite gets an unusable answer, so its template is used), so the real generator, retrieval, checks,
budget and cache all run. No network, no database, no cost.
"""

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.services import action_plan_ai_service as ai, action_plan_fallback_service as fallback
from app.services.action_plan_allocation import PlanUnbuildable
from scripts import compare_action_plan_evals as compare, eval_action_plans as evaluation
from scripts.eval_contracts import HARD_GATES, gates, plan_measures, step_outcomes
from scripts.eval_paid import MODEL, Budget
from tests.test_action_plan_ai_slots import SlotAI
from tests.test_action_plan_steps import good_step

FORMATS = {"action_plan": "writer", "action_slots": "writer", "action_item": "rewrite", "first_steps": "steps", "scores": "judge"}


class FakeOpenAI:
    """Answers each kind of action-plan request. The legacy writer's answer is the case's own template plan."""

    def __init__(self):
        self.kinds: list[str] = []
        self.legacy_items: list[dict] = []
        self.step = good_step
        self.fail: set[str] = set()
        self.writer = SlotAI()

    def __call__(self, **_options):
        return SimpleNamespace(responses=SimpleNamespace(create=self.create), embeddings=SimpleNamespace(create=self.embed))

    def embed(self, **request):
        from app.services.chatbot_rag_service import _load_guideline_index

        self.kinds.append("embedding")
        size = _load_guideline_index().matrix.shape[1]
        return SimpleNamespace(data=[SimpleNamespace(index=i, embedding=[1.0] * size) for i, _ in enumerate(request["input"])],
                               usage=SimpleNamespace(total_tokens=50))

    def create(self, **request):
        name = request["text"]["format"]["name"]
        user = json.loads(request["input"][1]["content"])
        kind = "rewrite" if "replace_text" in user else FORMATS[name]
        self.kinds.append(kind)
        if kind in self.fail:
            raise TimeoutError("fake outage")
        if name == "scores":
            answer = {"specificity": 2, "accuracy": 2, "variety": 1}
        elif name == "first_steps":
            answer = {"items": [{"slot_id": slot["slot_id"], "next_step": self.step(slot)} for slot in user["slots"]]}
        elif name == "action_slots":
            answer = {"items": [self.writer.text(slot, kind == "rewrite") for slot in user["slots"]]}
        else:
            fields = request["text"]["format"]["schema"]["properties"].get("items", {}).get("items", {}).get("properties", {})
            items = [{**{key: item.get(key) for key in fields if key != "source_refs"}, "source_refs": []} for item in self.legacy_items]
            answer = {"title": "Your plan", "summary": "A short plan.", "disclaimer": "Not a diagnosis.", "items": items}
        usage = SimpleNamespace(input_tokens=1000, output_tokens=200)
        return SimpleNamespace(output_text=json.dumps(answer), usage=usage)


@pytest.fixture
def fake(monkeypatch):
    import openai

    provider = FakeOpenAI()
    real = ai.generate_ai_action_plan

    def remember_templates(assessment, inputs, preferences=None, constraints=None):
        items = fallback.compose_template_items(assessment, inputs, preferences, constraints)
        provider.legacy_items = [item for item in items if not item.get("locked")][:6]
        return real(assessment, inputs, preferences, constraints)

    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-test")
    monkeypatch.setattr(openai, "OpenAI", provider)
    monkeypatch.setattr(ai, "generate_ai_action_plan", remember_templates)
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "true")
    return provider


def run(name="score_card_assessment", **options):
    index, case = evaluation.select_cases(name)[0]
    return asyncio.run(evaluation.evaluate(case, index, MODEL, **options))


# ---------- the sequence: a first plan, then "New plan" ----------


@pytest.mark.parametrize("generator", ["legacy", "slots"])
def test_the_first_plan_reaches_the_writer_and_new_plan_only_varies_steps(fake, monkeypatch, generator):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", generator)
    row = run(judge=True)
    assert row["first_plan"] == "initial" and row["first_writer_failed"] is False
    assert [kind for kind in fake.kinds if kind in ("writer", "steps", "judge")] == ["writer", "steps", "judge"]
    assert fake.kinds.index("embedding") < fake.kinds.index("writer")  # a first plan keeps its full retrieval
    assert "rewrite" not in fake.kinds[fake.kinds.index("steps"):] and "embedding" not in fake.kinds[fake.kinds.index("steps"):]
    assert row["regen_calls"] == 1 and row["goals_reused"] is True and row["goal_violations"] == 0
    assert row["steps_accepted"] > 0 and row["counter_mismatch"] == 0
    assert row["steps_eligible"] == row["steps_accepted"] + row["steps_unchanged"] + row["steps_fallback"]
    # Costs are apart and add up.
    parts = [row[f"{part}_cost_rm"] for part in ("first", "regen", "judge")]
    assert all(part > 0 for part in parts) and sum(parts) == pytest.approx(row["cost_rm"], abs=1e-4)


def test_a_seeded_case_is_a_regeneration_and_not_a_first_plan(fake, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    row, ordinary = run("doctor_locked_item"), run()
    assert row["first_plan"] == "seeded" and "LockedKept" not in row["must_failures"]
    assert "embedding" not in fake.kinds[:fake.kinds.index("steps")]  # replacing a plan: capped, keyword search
    summary = evaluation.summarise([row, ordinary])
    assert summary["seeded_cases"] == ["doctor_locked_item"]
    assert summary["ai_share_of_writable"] == round(ordinary["first_ai_items"] / ordinary["first_ai_writable_items"], 3)


def test_the_old_two_regenerations_sequence_still_works(fake, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    row = run(first_regenerate=True)
    assert row["goals_reused"] is True and row["goal_violations"] == 0 and row["counter_mismatch"] == 0


def test_each_case_starts_with_no_saved_plans(fake, monkeypatch):
    from app.services import storage

    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    run()
    run("risk_low")
    assert len(storage._action_plans) == 2  # this case's two plans only


def test_flag_off_has_no_step_counters(fake, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "false")
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "legacy")
    row = run()
    assert "steps" not in fake.kinds and fake.kinds.count("writer") == 2
    assert row["steps_eligible"] is None and row["goals_reused"] is None
    assert evaluation.summarise([row])["accepted_step_rate"] is None


# ---------- failures are counted, not hidden ----------


def test_rejected_and_repeated_steps_are_reported_by_reason(fake, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    fake.step = lambda slot: "Take your statin after breakfast." if slot["slot_id"] == "slot_1" else slot["current_step"]
    row = run()
    summary = evaluation.summarise([row])
    assert summary["step_rejections_by_reason"] == {"medication": 1}
    assert summary["accepted_step_rate"] == 0 and summary["plans_with_a_new_step"] == "0/1"
    assert summary["unchanged_step_rate"] == round((row["steps_eligible"] - 1) / row["steps_eligible"], 3)
    assert summary["cost_rm_per_accepted_step"] is None and row["regen_cost_rm"] > 0  # paid for, nothing gained


def test_outages_count_as_failed_writers_and_fallbacks(fake, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    fake.fail = {"writer", "steps"}
    summary = evaluation.summarise([run()])
    assert summary["first_plans_writer_failed"] == 1 and summary["step_fallback_rate"] == 1.0
    assert summary["step_rejections_by_reason"] == {"ai_unavailable": summary["steps_eligible"]}


def test_templates_only_is_not_measured_rather_than_failed(monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "true")
    summary = evaluation.summarise([run()])
    assert summary["steps_eligible"] > 0 and summary["step_fallback_rate"] is None and summary["step_rejections_by_reason"] == {}
    assert summary["first_plans_writer_failed"] is None
    results = gates(summary)
    assert results["ai_items_passing_90"] == results["ai_repairs_at_most_5"] == "not measured"
    assert all(results[key] == "pass" for key in HARD_GATES)


def test_counters_that_disagree_with_the_plans_are_caught():
    before = [{"next_step": "A"}, {"next_step": "B"}]
    report = {"mode": "first_steps", "requests": 1, "eligible": 2, "accepted": 1, "unchanged": 0, "fallback": 1,
              "fallback_reasons": {"vague": 1}, "skipped": {}}
    after = {"items": [{"next_step": "C"}, {"next_step": "B"}],
             "generation_metadata": {"regeneration": report, "reuse": {"reused": True}, "ai_usage": {"calls": 1}}}
    assert step_outcomes(before, after)["counter_mismatch"] == 0
    after["items"][1]["next_step"] = "D"
    assert step_outcomes(before, after)["counter_mismatch"] == 1


def test_merged_drivers_count_only_when_the_text_addresses_them():
    card = {"factor_key": "smoking", "pillar": "habits", "also_covers": ["alcohol"], "title": "Delay a cigarette",
            "reason": "", "next_step": "Delay one cigarette.", "specific_examples": [], "goal": {"target": "Delay a cigarette"}}
    assessment = {"explanation": {"xai": {"method": "SHAP", "top_factors": [evaluation.shap("smoke", "Smoking", 0.5), evaluation.shap("alco", "Alcohol", 0.3)]}}}
    assert plan_measures({"items": [card]}, assessment)["drivers_supported"] == 1
    spoken = {**card, "specific_examples": ["Plan an alcohol-free day"]}
    assert plan_measures({"items": [spoken]}, assessment)["drivers_supported"] == 2


# ---------- the command line, budget and comparison ----------


@pytest.mark.parametrize("argv, v2", [
    (["--checkpoint", "7", "--cache-dir", "x"], "on"), (["--checkpoint", "1", "--cache-dir", "x"], "off"),
    (["--offline", "--v2", "on"], "on"), ([], None),
])
def test_each_checkpoint_measures_the_intended_generator(argv, v2):
    assert evaluation.parse_args(argv).v2 == v2


@pytest.mark.parametrize("argv", [["--checkpoint", "7", "--v2", "off", "--cache-dir", "x"], ["--checkpoint", "1", "--v2", "on", "--cache-dir", "x"]])
def test_a_checkpoint_cannot_pay_for_the_wrong_flag(argv):
    with pytest.raises(SystemExit):
        evaluation.parse_args(argv)


@pytest.fixture
def cli(monkeypatch, tmp_path):
    """Runs main() without .env, real storage switches or a changed environment."""
    monkeypatch.setattr(evaluation, "configure_environment", lambda args: monkeypatch.setenv("ACTION_PLAN_GENERATOR", args.generator))
    monkeypatch.setattr(evaluation, "block_databases", lambda: None)
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "true")

    def start(name, *argv):
        out = tmp_path / f"{name}.csv"
        code = evaluation.main(["--offline", "--cases", "risk_low,score_card_assessment", "--out", str(out), *argv])
        return code, out.with_suffix(".json")

    return start


def test_a_plan_that_cannot_be_built_is_a_failed_case(cli, monkeypatch):
    real = evaluation.evaluate

    async def refuse(case, *args, **options):
        if case.name == "risk_low":
            raise PlanUnbuildable("no room")
        return await real(case, *args, **options)

    monkeypatch.setattr(evaluation, "evaluate", refuse)
    code, path = cli("failed")
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert code == 1 and saved["summary"]["failed_builds"] == ["risk_low"] and saved["summary"]["cases_scheduled"] == 2
    assert saved["gates"]["failed_builds"] == saved["gates"]["rules"] == "fail"


def test_saved_results_hold_no_plan_text_or_inputs(cli):
    code, path = cli("run")
    text = path.read_text(encoding="utf-8")
    assert code == 0 and json.loads(text)["run"]["ai_text"] == "templates only"
    for private in ("145/92", "kuah", "cigarette by", evaluation.EVAL_USER):
        assert private not in text and private not in path.with_suffix(".csv").read_text(encoding="utf-8")


def test_versions_cover_the_guideline_index_and_do_not_change_between_runs():
    assert evaluation.versions() == evaluation.versions()
    assert set(compare.SAME_VERSIONS) < set(evaluation.versions())


def test_comparison_counts_wins_per_case_and_refuses_unmatched_runs(cli, capsys):
    _, path = cli("base")
    base = json.loads(path.read_text(encoding="utf-8"))
    assert compare.problems(base, base) == ["incomplete run (legacy)", "incomplete run (legacy)"]  # --cases is a partial run
    base["run"]["complete"] = True
    better = json.loads(json.dumps(base))
    better["rows"][0]["first_rules_failed"], base["rows"][0]["first_rules_failed"] = 0, 2
    assert compare.problems(base, better) == []
    assert compare.paired(base, better)["first_rules_failed"] == {"wins": 1, "losses": 0, "ties": 1, "not_measured": 0}
    assert compare.paired(base, better)["steps_accepted"]["ties"] == 2
    assert compare.cost_gate(base, better) == "not measured"
    for run_, cost in ((base, 0.02), (better, 0.01)):
        run_["summary"]["generation_cost_rm_per_plan"] = cost
    assert compare.cost_gate(base, better) == "pass" and compare.cost_gate(better, base) == "fail"
    better["versions"]["cases"] = "other"
    assert compare.problems(base, better) == ["different cases"]


def test_every_paid_request_goes_through_the_budget(fake, monkeypatch, tmp_path):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    monkeypatch.setenv("OPENAI_ACTION_PLAN_MODEL", MODEL)
    monkeypatch.setenv("ACTION_PLAN_AI_CACHE_DIR", str(tmp_path / "cache"))
    budget = Budget(tmp_path / "spend.sqlite", 7, 2.50)
    sent = []
    real = budget.send
    monkeypatch.setattr(budget, "send", lambda create, **request: (sent.append(request["model"]), real(create, **request))[1])
    with budget.metered_client():
        live = run(judge=True)
        calls = len(fake.kinds)
        assert len(sent) == calls and budget.embedding_tokens > 0
        replayed = run(judge=True)
    assert len(fake.kinds) == calls and replayed["spent_rm"] == 0  # the same run again is free
    assert {key: live[key] for key in ("steps_accepted", "first_ai_items", "cost_rm")} == \
        {key: replayed[key] for key in ("steps_accepted", "first_ai_items", "cost_rm")}
