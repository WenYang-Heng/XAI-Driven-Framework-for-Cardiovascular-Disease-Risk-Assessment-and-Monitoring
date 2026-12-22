"""Commit 7 (free part): the evaluation measures first plans and "New plan" separately, and counts what really happened.

The OpenAI package is replaced by a fake (a legacy rewrite gets an unusable answer, so its template is used), so the real generator, retrieval, checks,
budget and cache all run. No network, no database, no cost.
"""

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from app.services import action_plan_ai_service as ai, action_plan_fallback_service as fallback, chatbot_rag_service as rag
from app.services.action_plan_allocation import PlanUnbuildable
from app.services.guideline_sources import GUIDELINE_SOURCES
from scripts import compare_action_plan_evals as compare, eval_action_plans as evaluation
from scripts.eval_contracts import HARD_GATES, gates, may_vary, plan_measures, step_outcomes
from scripts.eval_paid import MODEL, Budget, CaseMeter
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
        self.drop_slots = 0
        self.judge_answer = None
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
            answer = {"items": [self.writer.text(slot, kind == "rewrite") for slot in user["slots"]][self.drop_slots:]}
        else:
            fields = request["text"]["format"]["schema"]["properties"].get("items", {}).get("items", {}).get("properties", {})
            items = [{**{key: item.get(key) for key in fields if key != "source_refs"}, "source_refs": []} for item in self.legacy_items]
            answer = {"title": "Your plan", "summary": "A short plan.", "disclaimer": "Not a diagnosis.", "items": items}
        usage = SimpleNamespace(input_tokens=1000, output_tokens=200)
        text = self.judge_answer if name == "scores" and self.judge_answer else json.dumps(answer)
        return SimpleNamespace(output_text=text, usage=usage)


@pytest.fixture(scope="module", autouse=True)
def guideline_index(tmp_path_factory):
    """The real index is built from copyrighted PDFs and is not in Git. Without it (CI, a new checkout) use a made-up
    one, so these tests still run the real loading and retrieval."""
    if (rag.INDEX_DIR / "guideline_chunks.json").exists():
        yield
        return
    folder = tmp_path_factory.mktemp("guideline_index")
    topics = ("blood pressure", "salt and food", "physical activity", "smoking", "weight", "alcohol", "sleep", "cholesterol")
    chunks = [
        {"id": f"made-up-{i}", "source_id": source.id, "section": topic, "page": 1, "text": f"Made-up test passage about {topic}."}
        for i, (source, topic) in enumerate((source, topic) for source in GUIDELINE_SOURCES for topic in topics)
    ]
    (folder / "guideline_chunks.json").write_text(json.dumps({"embedding_model": rag.embedding_model(), "chunks": chunks}), encoding="utf-8")
    np.save(folder / "guideline_embeddings.npy", np.full((len(chunks), 4), 0.5, dtype=np.float32))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(rag, "INDEX_DIR", folder)
        rag._load_guideline_index.cache_clear()
        yield
    rag._load_guideline_index.cache_clear()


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


CARD = {"factor_key": "activity", "pillar": "exercise", "source": "ai", "locked": False, "template_id": None, "timeframe": "This week",
        "goal": {"target": "10-minute walk"}, "specific_examples": [], "title": "Walk"}


def _pair(**report):
    before = [{**CARD, "next_step": "A"}, {**CARD, "next_step": "B"}, {**CARD, "next_step": "C", "locked": True}]
    after = [{**before[0], "next_step": "New"}, dict(before[1]), dict(before[2])]
    counts = {"mode": "first_steps", "requests": 1, "eligible": 2, "accepted": 1, "unchanged": 0, "fallback": 1,
              "fallback_reasons": {"vague": 1}, "skipped": {"doctor": 1}, **report}
    return before, {"items": after, "generation_metadata": {"regeneration": counts, "reuse": {"reused": True}, "ai_usage": {"calls": 1}}}


def test_counters_that_agree_with_the_plans_pass():
    row = step_outcomes(*_pair())
    assert row["step_problems"] == [] and row["counter_mismatch"] == 0


@pytest.mark.parametrize("report, problem", [
    ({"accepted": 2, "fallback": 0, "fallback_reasons": {}}, "accepted_count"), ({"unchanged": 1}, "outcomes_do_not_add_up"),
    ({"fallback_reasons": {}}, "reasons_do_not_add_up"), ({"skipped": {}}, "items_do_not_add_up"), ({"requests": 2}, "request_ceiling"),
])
def test_counters_that_disagree_are_caught(report, problem):
    row = step_outcomes(*_pair(**report))
    assert problem in row["step_problems"] and row["counter_mismatch"] == 1


def test_a_changed_fixed_action_or_other_text_is_caught():
    before, after = _pair()
    after["items"][0]["next_step"], after["items"][2]["next_step"] = "A", "Changed"  # one change still, but the doctor's
    assert step_outcomes(before, after)["step_problems"] == ["fixed_action_changed"]
    before, after = _pair()
    after["items"][1]["title"] = "Run"
    assert step_outcomes(before, after)["step_problems"] == ["other_text_changed"]
    before, after = _pair()
    after["items"].pop()
    assert step_outcomes(before, after)["step_problems"] == ["item_count_changed"]


@pytest.mark.parametrize("change", [
    {"locked": True}, {"source": "doctor"}, {"template_id": "bp_same_encounter"}, {"factor_key": "bp_urgent"}, {"factor_key": "high_risk"},
    {"timeframe": "Within one month"}, {"next_step": "Book within one week."}, {"specific_examples": ["Ask the clinic for help quitting smoking"]},
])
def test_the_evaluations_own_eligibility_rule(change):
    assert may_vary({**CARD, "next_step": "Walk."}) and not may_vary({**CARD, "next_step": "Walk.", **change})


# ---------- 7b: delivery, cost and judge accounting ----------


def test_missing_slots_show_in_delivery_and_not_only_in_the_repair_rate(fake, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    full = run()
    fake.drop_slots = 3
    row = run()
    assert row["proposals_missing"] == 3 and row["proposals_received"] == row["slots_expected"] - 3
    summary = evaluation.summarise([row])
    assert summary["ai_repair_rate"] == 0  # looks perfect on its own
    assert summary["ai_delivery_rate"] == round((full["slots_expected"] - 3) / full["slots_expected"], 3)
    assert summary["ai_delivery"]["proposals_missing"] == 3


def test_a_failed_writer_delivers_nothing(fake, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    fake.fail = {"writer"}
    row = run()
    assert row["slots_expected"] > 0 and row["proposals_received"] == row["ai_items_saved"] == 0
    assert row["proposals_missing"] == row["slots_expected"]


def test_text_replaced_by_the_final_check_is_counted(fake, monkeypatch):
    from app.services import action_plan_grounding as grounding

    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    real, calls = grounding.failing_items, []

    def first_ai_item_once(plan, *args):
        calls.append(1)
        return [next(i for i, item in enumerate(plan["items"]) if item["source"] == "ai")] if len(calls) == 1 else real(plan, *args)

    monkeypatch.setattr(grounding, "failing_items", first_ai_item_once)
    row = run()
    assert row["final_check_replaced"] == 1 and row["lost_later"] == 1
    assert row["ai_items_saved"] == row["proposals_received"] - 1


@pytest.mark.parametrize("answer, outage", [("not json", False), ('{"specificity": 9, "accuracy": 1, "variety": 1}', False), (None, True)])
def test_a_failed_judge_keeps_the_case_and_is_never_a_score(fake, monkeypatch, answer, outage):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    fake.judge_answer, fake.fail = answer, {"judge"} if outage else set()
    row = run(judge=True)
    assert row["judge_status"].startswith("failed:") and row["judge_accuracy"] is None and row["steps_accepted"] > 0
    assert (row["judge_cost_rm"] > 0) == (not outage)  # an unusable answer was still paid for
    fake.judge_answer, fake.fail = None, set()
    summary = evaluation.summarise([row, run(judge=True)])
    assert summary["judge_accuracy"] == 2 and summary["judged_pairs"] == 1 and sum(summary["judge_failures"].values()) == 1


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


@pytest.fixture
def metered(fake, monkeypatch, tmp_path):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    monkeypatch.setenv("OPENAI_ACTION_PLAN_MODEL", MODEL)
    monkeypatch.setenv("ACTION_PLAN_AI_CACHE_DIR", str(tmp_path / "cache"))
    return Budget(tmp_path / "spend.sqlite", 7, 2.50)


def metered_run(budget, name="score_card_assessment"):
    meter = CaseMeter(budget)
    with budget.metered_client(), meter.running():
        return run(name, judge=True, meter=meter)


def test_two_cases_never_share_one_answer(fake, metered, monkeypatch):
    index, case = evaluation.select_cases("score_card_assessment")[0]
    twin = replace(case, name="twin")  # the same patient, so every request is identical
    for each in (case, twin):
        meter = CaseMeter(metered)
        with metered.metered_client(), meter.running():
            asyncio.run(evaluation.evaluate(each, index, MODEL, judge=True, meter=meter))
    assert [fake.kinds.count(kind) for kind in ("writer", "steps", "judge")] == [2, 2, 2]


def test_a_replay_costs_nothing_now_and_reports_the_same_equivalent_cost(fake, metered):
    live = metered_run(metered)
    calls = len(fake.kinds)
    replayed = metered_run(metered)
    assert len(fake.kinds) == calls and replayed["spent_rm"] == 0
    assert live["embedding_tokens"] == replayed["embedding_tokens"] == 50 and live["embedding_cost_known"]
    assert live["spent_rm"] == pytest.approx(live["cost_rm"], abs=1e-6) and replayed["cost_rm"] == live["cost_rm"]
    assert sum(live[f"{part}_cost_rm"] for part in ("first", "regen", "judge", "embedding")) == pytest.approx(live["cost_rm"], abs=5e-6)
    assert metered.balance() > live["spent_rm"]  # the ledger is conservative: another exchange rate


def test_an_old_cache_without_embedding_costs_is_marked_unknown(fake, metered, tmp_path):
    metered_run(metered)
    for path in (tmp_path / "cache").rglob("embedding-*.json"):
        path.unlink()
    summary = evaluation.summarise([metered_run(metered)])
    assert summary["generation_cost_rm_per_plan"] is None  # not measured, rather than too low


def test_a_failed_case_reports_its_cost_and_leaves_none_for_the_next(fake, metered, monkeypatch):
    from app.services import action_plan_service as service

    real = service._ground_final_plan

    def refuse(*args):
        raise PlanUnbuildable("no room")

    monkeypatch.setattr(service, "_ground_final_plan", refuse)
    meter = CaseMeter(metered)
    with metered.metered_client(), meter.running(), pytest.raises(PlanUnbuildable):
        run("risk_low", meter=meter)
    failed = evaluation.unfinished("risk_low", "unbuildable", MODEL, meter)
    assert failed["spent_rm"] == pytest.approx(failed["generation_cost_rm"], abs=5e-6) and failed["spent_rm"] > 0
    monkeypatch.setattr(service, "_ground_final_plan", real)
    row = metered_run(metered)
    assert row["embedding_tokens"] == 50  # its own only
    summary, alone = evaluation.summarise([row], [failed]), evaluation.summarise([row])
    assert summary["spent_rm_this_run"] == pytest.approx(row["spent_rm"] + failed["spent_rm"])
    assert summary["generation_cost_rm_per_plan"] > alone["generation_cost_rm_per_plan"]
    assert summary["failed_builds"] == ["risk_low"] and summary["cases_scheduled"] == 2


@pytest.fixture
def live_cli(fake, cli, monkeypatch, tmp_path):
    """The paid command with the fake provider, a temporary ledger and a temporary cache."""
    monkeypatch.setenv("OPENAI_ACTION_PLAN_MODEL", MODEL)
    monkeypatch.setenv("ACTION_PLAN_AI_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(evaluation, "Budget", lambda _path, checkpoint, limit: Budget(tmp_path / "spend.sqlite", checkpoint, limit))

    def start(*argv):
        out = tmp_path / "live.csv"
        code = evaluation.main(["--checkpoint", "7", "--generator", "slots", "--cache-dir", str(tmp_path / "cache"),
                                "--cases", "risk_low,score_card_assessment", "--out", str(out), *argv])
        path = out.with_suffix(".json")
        return code, json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    return start


def test_a_crashed_case_in_a_paid_run_still_leaves_a_report(live_cli, monkeypatch):
    real = evaluation.evaluate

    async def crash(case, *args, **options):
        row = await real(case, *args, **options)
        if case.name == "risk_low":
            raise RuntimeError("private detail 145/92")
        return row

    monkeypatch.setattr(evaluation, "evaluate", crash)
    code, saved = live_cli()
    assert code == 1 and saved["summary"]["failed_builds"] == ["risk_low"] and len(saved["rows"]) == 1
    assert saved["run"]["unfinished"][0]["status"] == "error:RuntimeError" and "private" not in json.dumps(saved)
    assert saved["summary"]["spent_rm_this_run"] > saved["rows"][0]["spent_rm"] > 0
    assert saved["run"]["ai_text"] == "live" and saved["run"]["ledger_rm"] > saved["summary"]["spent_rm_this_run"]


def test_a_budget_stop_reports_what_was_spent_on_the_unfinished_case(live_cli, monkeypatch):
    real = Budget.adjust

    def stop_at_the_second_judge(self, amount):
        real(self, amount)
        if live_cli.fake.kinds.count("judge") == 1 and live_cli.fake.kinds.count("steps") == 2 and amount > 0:
            raise evaluation.BudgetStop("limit")

    live_cli.fake = __import__("openai").OpenAI
    monkeypatch.setattr(Budget, "adjust", stop_at_the_second_judge)
    code, saved = live_cli()
    assert code == 2 and saved["run"]["stopped"] == "limit" and saved["run"]["complete"] is False
    entry, = saved["run"]["unfinished"]
    assert entry["status"] == "stopped" and entry["spent_rm"] > 0 and saved["summary"]["failed_builds"] == []
    assert saved["summary"]["spent_rm_this_run"] == pytest.approx(saved["rows"][0]["spent_rm"] + entry["spent_rm"], abs=2e-6)


@pytest.mark.parametrize("failed_in", ["baseline", "candidate", "both"])
def test_every_scheduled_case_is_in_every_paired_measure(cli, failed_in):
    _, path = cli("pairs")
    base = json.loads(path.read_text(encoding="utf-8"))
    other = json.loads(json.dumps(base))
    for label, each in (("baseline", base), ("candidate", other)):
        each["run"]["complete"] = True
        if failed_in in (label, "both"):
            each["summary"]["failed_builds"] = [each["rows"].pop(0)["case"]]
    assert compare.problems(base, other) == []
    result = compare.paired(base, other)
    assert all(sum(counts.values()) == 2 for counts in result.values())
    expected = {"baseline": ("wins", 1), "candidate": ("losses", 1), "both": ("ties", 2)}[failed_in]
    assert result["built"][expected[0]] == expected[1]
    assert result["first_rules_failed"]["not_measured"] == 1


@pytest.mark.parametrize("key, value", [("model", "gpt-x"), ("judge_rubric", "new"), ("rm_per_usd", 5.0), ("prices_usd_per_million", {"input": 9})])
def test_runs_with_another_model_judge_or_price_are_not_compared(cli, key, value):
    _, path = cli("basis")
    base = json.loads(path.read_text(encoding="utf-8"))
    base["run"]["complete"] = True
    other = json.loads(json.dumps(base))
    other["run"]["basis"][key] = value
    assert compare.problems(base, other) == [f"different {key.replace('_', ' ')}"]
    base["rows"].append(base["rows"][0])
    assert "a case name appears twice" in compare.problems(base, base)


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


# ---------- 7d: Luna pricing, records of the run, and reports when nothing worked ----------


def test_each_input_token_is_billed_at_one_rate():
    price = evaluation.PRICES_USD_PER_MILLION[MODEL]
    assert price == {"input": 0.10, "cached_input": 0.01, "cache_write": 0.125, "output": 0.50}
    expected = (1000 * 0.10 + 4000 * 0.01 + 7000 * 0.125 + 300 * 0.50) / 1e6 * evaluation.USD_TO_MYR
    assert evaluation.cost_rm(MODEL, 12000, 4000, 300, 7000) == pytest.approx(expected)
    old = evaluation.PRICES_USD_PER_MILLION["gpt-4.1-mini"]  # no cache-write price: the ordinary rate
    assert evaluation.cost_rm("gpt-4.1-mini", 1000, 0, 0, 1000) == pytest.approx(1000 * old["input"] / 1e6 * evaluation.USD_TO_MYR)


def test_the_budget_covers_a_request_that_is_all_cache_writes(tmp_path):
    held = []

    def provider(**request):
        held.append(budget.balance())
        tokens = len(json.dumps(request).encode())  # more tokens than this text can really have
        return SimpleNamespace(usage=SimpleNamespace(input_tokens=tokens, output_tokens=request["max_output_tokens"]))

    budget = Budget(tmp_path / "spend.sqlite", 7, 2.50)
    budget.send(provider, model=MODEL, input="x" * 20000)
    written = (20000 * 0.125 + 4096 * 0.50) / 1e6 * 5
    assert held[0] >= budget.balance() >= written


def test_cache_writes_reach_the_reported_cost(fake, metered, monkeypatch):
    real = fake.create

    def with_writes(**request):
        response = real(**request)
        response.usage.input_tokens_details = SimpleNamespace(cached_tokens=0, cache_write_tokens=1000)
        return response

    plain = metered_run(metered)
    monkeypatch.setattr(fake, "create", with_writes)
    monkeypatch.setenv("ACTION_PLAN_AI_CACHE_DIR", ai.cache_dir().as_posix() + "-writes")
    row = metered_run(metered)
    assert row["cache_write_tokens"] == row["input_tokens"] > 0
    assert row["cost_rm"] - plain["cost_rm"] == pytest.approx(row["input_tokens"] * 0.025 / 1e6 * evaluation.USD_TO_MYR, abs=2e-6)


def test_templates_only_has_no_delivery_rate_but_an_outage_has_zero(fake, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    fake.fail = {"writer"}
    assert evaluation.summarise([run()])["ai_delivery_rate"] == 0
    monkeypatch.setenv("OPENAI_API_KEY", "")
    summary = evaluation.summarise([run()])
    assert summary["ai_delivery_rate"] is None and set(summary["ai_delivery"].values()) == {None}


def test_a_run_where_every_case_fails_still_writes_its_report(live_cli, monkeypatch):
    real = evaluation.evaluate

    async def crash(case, *args, **options):
        await real(case, *args, **options)
        raise TypeError("private detail")

    monkeypatch.setattr(evaluation, "evaluate", crash)
    code, saved = live_cli()
    assert code == 1 and saved["rows"] == [] and saved["gates"] == {"failed_builds": "fail"}
    assert saved["summary"]["failures"] == {"error:TypeError": 2} and saved["summary"]["spent_rm_this_run"] > 0
    assert saved["run"]["ledger_rm"] > 0 and saved["run"]["complete"] is False and "private" not in json.dumps(saved)


def test_a_run_records_its_settings_model_and_dates(live_cli, fake, monkeypatch):
    real = fake.create

    def named(**request):
        response = real(**request)
        response.model = "gpt-6-luna"
        return response

    monkeypatch.setattr(fake, "create", named)
    code, saved = live_cli()
    recorded, base = saved["run"], saved["run"]["basis"]
    assert code == 0 and recorded["returned_models"] == ["gpt-6-luna"]
    assert recorded["started_at"] <= recorded["answers_from"] <= recorded["answers_until"] <= recorded["finished_at"]
    assert base["model"] == base["judge_model"] == "gpt-6-luna" and base["judge_effort"] == "none"
    assert base["writer_settings"] == {"reasoning": {"effort": "none"}} and base["openai_sdk"]
    assert (base["writer_max_output_tokens"], base["steps_max_output_tokens"], base["judge_max_output_tokens"]) == (4096, 1000, 128)
    saved["run"]["complete"] = True
    for change in ({"writer_settings": {"reasoning": {"effort": "low"}}}, {"openai_sdk": "9.9"}):
        other = json.loads(json.dumps(saved))
        other["run"]["basis"].update(change)
        assert len(compare.problems(saved, other)) == 1
    other = json.loads(json.dumps(saved))
    other["run"]["returned_models"] = ["gpt-6-luna-new"]
    assert compare.problems(saved, other) == ["the provider reported different models"]


def test_a_measured_run_ignores_the_effort_in_the_environment(monkeypatch, tmp_path):
    import os

    saved = dict(os.environ)
    try:
        os.environ["OPENAI_ACTION_PLAN_REASONING_EFFORT"] = "high"
        evaluation.configure_environment(evaluation.parse_args(["--checkpoint", "7", "--cache-dir", str(tmp_path)]))
        assert os.environ["OPENAI_ACTION_PLAN_REASONING_EFFORT"] == "none" and os.environ["OPENAI_ACTION_PLAN_MODEL"] == "gpt-6-luna"
    finally:
        os.environ.clear()
        os.environ.update(saved)
