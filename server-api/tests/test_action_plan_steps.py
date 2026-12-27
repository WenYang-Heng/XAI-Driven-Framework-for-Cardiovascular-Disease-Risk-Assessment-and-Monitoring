"""Commit 6 (ACTION_PLAN_V2_ENABLED): New plan with unchanged inputs varies only the first steps, in one request.

Design: docs/action-plan-generator-architecture.md §4.5. The OpenAI package itself is replaced, so the tests see
every request, the SDK retry setting and any embedding call. No network, no database.
"""

import asyncio
import json
import re
from types import SimpleNamespace

import pytest

from app.services import action_plan_ai_service as ai, action_plan_directives, action_plan_reuse as reuse, action_plan_service, action_plan_steps as steps
from app.services.action_plan_directives import CareDirective
from app.services.action_plan_goals import WEEK_ORDER
from app.services.action_plan_limited_items import encourages_limited_item
from tests.conftest import DEFAULT_INPUT, PREFS, USER, generate
from tests.test_action_plan_reuse import regenerate, signatures
from tests.test_clinician_review import BASE, DOCTOR, as_doctor, as_patient, assigned, doctors  # noqa: F401  (fixtures)


class Transport:
    """Stands in for openai.OpenAI. `answer(slots) -> entries | str | Exception` decides the reply."""

    def __init__(self):
        self.requests: list[dict] = []
        self.options: list[dict] = []
        self.embeddings = 0
        self.answer = lambda slots: [{"slot_id": slot["slot_id"], "next_step": good_step(slot)} for slot in slots]

    def __call__(self, **options):
        self.options.append(options)
        return SimpleNamespace(responses=SimpleNamespace(create=self.create), embeddings=SimpleNamespace(create=self.embed))

    def embed(self, **request):
        self.embeddings += 1
        raise RuntimeError("no embeddings in tests")

    def create(self, **request):
        self.requests.append(request)
        reply = self.answer(json.loads(request["input"][1]["content"]).get("slots"))
        if isinstance(reply, Exception):
            raise reply
        text = reply if isinstance(reply, str) else json.dumps({"items": reply})
        return SimpleNamespace(output_text=text, usage=SimpleNamespace(input_tokens=500, output_tokens=60))

    def sent(self) -> dict:
        return json.loads(self.requests[-1]["input"][1]["content"])


def good_step(slot: dict) -> str:
    """A safe, different step that repeats the goal's own words and one of its days."""
    days = slot["goal"]["suggested_days"]
    return f"{slot['goal']['target']}, starting {days[0].title()} after breakfast." if days else f"{slot['goal']['target']}, starting tomorrow."


@pytest.fixture(autouse=True)
def v2(monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "true")


@pytest.fixture
def first(client, patient):
    """A saved V2 template plan (made without an API key)."""
    return generate(client)


@pytest.fixture
def transport(first, monkeypatch):
    import openai

    fake = Transport()
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(openai, "OpenAI", fake)
    return fake


def again(client, preferences=None):
    response = regenerate(client, preferences)
    assert response.status_code == 200, response.text
    plan = response.json()["action_plan"]
    return plan, plan["generation_metadata"]["regeneration"]


def next_steps(plan):
    return [item["next_step"] for item in plan["items"]]


# ---------- the happy path ----------


def test_only_first_steps_change_and_goals_stay(client, first, transport):
    plan, report = again(client)
    assert report["mode"] == "first_steps" and report["eligible"] > 0
    assert (report["accepted"], report["fallback"], report["requests"]) == (report["eligible"], 0, 1), report
    assert signatures(plan) == signatures(first) and next_steps(plan) != next_steps(first)
    for before, after in zip(first["items"], plan["items"]):
        changed = {field for field in reuse.CONTENT_FIELDS if before.get(field) != after.get(field)}
        assert changed <= {"next_step"}
    loaded = client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").json()["action_plan"]
    assert next_steps(loaded) == next_steps(plan)
    # A template plan showing AI-written steps is no longer labelled rules only; who wrote each step is kept apart.
    assert plan["generated_by"] == "ai_assisted"
    authors = [extra.get("step_source") for extra in plan["generation_metadata"]["item_meta"].values()]
    assert authors.count("ai") == report["accepted"]
    assert [item["source"] for item in plan["items"]] == [item["source"] for item in first["items"]]


def test_one_request_without_sdk_retries_or_embeddings(client, first, transport):
    plan, _ = again(client)
    assert len(transport.requests) == 1 and transport.embeddings == 0
    assert transport.options[-1]["max_retries"] == 0
    assert plan["generation_metadata"]["ai_usage"]["calls"] == 1


def test_a_second_new_plan_varies_again_and_remembers_the_step_author(client, first, transport):
    second, _ = again(client)
    transport.answer = lambda slots: RuntimeError("timeout")
    third, report = again(client)
    assert next_steps(third) == next_steps(second) and report["accepted"] == 0
    authors = lambda plan: [extra.get("step_source") for extra in plan["generation_metadata"]["item_meta"].values()]  # noqa: E731
    assert sorted(map(str, authors(third))) == sorted(map(str, authors(second)))


# ---------- what is sent ----------


def test_the_request_holds_no_ids_health_values_or_doctor_text(client, patient, assigned, monkeypatch):
    import openai

    directive = CareDirective(doctor_note="Private note about Aminah", foods_to_avoid=["durian"], diet_focus=["soup of the day"])
    action_plan_directives.save_directive(DOCTOR, USER, directive)
    plan = generate(client)
    as_doctor(monkeypatch)
    client.post(f"{BASE}/{plan['action_plan_id']}/items",
                json={"title": "Bring your BP diary to clinic", "next_step": "Put the diary in your bag.", "pillar": "habits"})
    as_patient(monkeypatch)
    fake = Transport()
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(openai, "OpenAI", fake)
    after, report = again(client)
    assert report["skipped"]["doctor"] == 1 and len(fake.requests) == 1
    assert set(fake.sent()) == {"user_preferences", "limits", "slots"}
    assert all(set(slot) == {"slot_id", "pillar", "goal", "current_step"} for slot in fake.sent()["slots"])
    message = fake.requests[0]["input"][1]["content"]
    ids = [USER, DOCTOR, "a-1", plan["action_plan_id"], *(item["action_item_id"] for item in plan["items"])]
    values = [f"{DEFAULT_INPUT['systolic_bp']}/{DEFAULT_INPUT['diastolic_bp']}", "0.62", str(DEFAULT_INPUT["weight"])]
    for secret in [*ids, *values, "Aminah", "durian", "soup of the day", "diary"]:
        assert secret not in message, secret
    doctor = next(item for item in after["items"] if item["source"] == "doctor")
    assert doctor["next_step"] == "Put the diary in your bag."


# ---------- 6b: a saved goal or step that quotes the patient's health is never sent ----------

SENSITIVE = [
    "With your BMI of 31.8, start with a short walk after dinner.", "Your reading of 145/92 is up, so take a walk.",
    "At 92 kg, take the stairs.", "Bring 145 down with less salt.", "Your cholesterol of 6.2 mmol/l needs less santan.",
    "Take a walk, as your risk is 62%.", "At age 62, walk slowly.", "Walk after dinner for your diabetes.",
    "You smoke 12 cigarettes, so delay one.", "Walk to bring down your high blood pressure.", "Keep below the 140/90 threshold.",
]


@pytest.mark.parametrize("text", SENSITIVE)
def test_health_details_are_detected(text):
    assert steps.has_sensitive_content(text)


def test_no_eligible_template_card_is_mistaken_for_health_details():
    from app.services import action_plan_fallback_service as fallback
    from tests.template_grid import PATIENTS, PREFERENCES, _assessment
    from app.services.action_plan_constraints import build_constraints
    from app.services.action_plan_factors import ordered_factors

    checked = 0
    for (risk, inputs), prefs in ((patient, prefs) for patient in PATIENTS.values() for prefs in PREFERENCES[::9]):
        assessment = _assessment(risk)
        limits = build_constraints(assessment, inputs, [factor.key for factor in ordered_factors(assessment, inputs)], prefs)
        for item in fallback.compose_template_items(assessment, inputs, prefs, limits):
            if steps.skip_reason(item) is None:
                checked += 1
                assert not any(steps.has_sensitive_content(item[field]) for field in ("target", "next_step")), item["next_step"]
    assert checked > 50


def _rewrite_steps(plan, text, only_first=False):
    from app.services import storage

    rows = [row for row in storage._action_items if row["action_plan_id"] == plan["action_plan_id"]]
    meta = {item["action_item_id"]: item for item in plan["items"]}
    eligible = [row for row in rows if steps.skip_reason({**meta[row["action_item_id"]], "target": ""}) is None]
    for row in eligible[:1] if only_first else eligible:
        row["next_step"] = text
    return len(eligible)


def test_a_step_quoting_a_measurement_is_left_out_and_the_others_continue(client, first, transport, monkeypatch):
    monkeypatch.setattr(action_plan_service, "_reuse_safety_problem", lambda *args: None)  # any saved step, however it got there
    eligible = _rewrite_steps(first, SENSITIVE[0], only_first=True)
    plan, report = again(client)
    assert report["skipped"]["sensitive_content"] == 1 and report["accepted"] == report["eligible"] == eligible - 1 > 0
    assert "31.8" not in json.dumps(transport.requests) and "BMI" not in transport.requests[0]["input"][1]["content"]
    assert next_steps(plan).count(SENSITIVE[0]) == 1  # the patient still sees the saved step
    assert "31.8" not in json.dumps(report)  # counts only


def test_a_measurement_in_the_goal_is_not_sent_either(monkeypatch):
    monkeypatch.setattr(ai, "generate_ai_first_steps", lambda *_: pytest.fail("the AI was called"))
    _, report = steps.vary_first_steps([{**WALK, "target": "Walk to lower 145/92"}], PREFS, None, None, None, None)
    assert report["skipped"] == {"sensitive_content": 1} and report["requests"] == 0


def test_no_request_when_every_slot_is_excluded(client, first, transport, monkeypatch):
    monkeypatch.setattr(action_plan_service, "_reuse_safety_problem", lambda *args: None)
    eligible = _rewrite_steps(first, SENSITIVE[0])
    _, report = again(client)
    assert report["skipped"]["sensitive_content"] == eligible and report["eligible"] == 0
    assert transport.requests == [] and report["requests"] == 0 and report["fallback_rate"] is None


def test_the_prompts_ask_for_short_steps_and_whole_goals():
    steps_prompt, slots_prompt = ai._system_prompt_steps(), ai._system_prompt_slots()
    assert "about 12 words" in steps_prompt and "over 18 words is rejected" in steps_prompt
    assert "Never split the goal" in slots_prompt and "mmol/L" in slots_prompt and "mg/dL" not in slots_prompt


def test_flag_off_keeps_the_old_slots_prompt(monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "false")
    assert "Never split the goal" not in ai._system_prompt_slots()
    assert ai.generation_settings("slots")["prompt_version"].startswith("action-plan-slots-2026-12-13+")


# ---------- failures keep the saved step ----------


@pytest.mark.parametrize("reply, reason", [
    (lambda slots: TimeoutError("slow"), "ai_unavailable"),
    (lambda slots: "not json", "unreadable_response"),
    (lambda slots: "[]", "unreadable_response"),
    (lambda slots: [], "missing"),
    (lambda slots: [{"slot_id": "slot_99", "next_step": "Walk"}], "missing"),
])
def test_an_unusable_answer_keeps_every_step_with_one_request(client, first, transport, reply, reason):
    transport.answer = reply
    plan, report = again(client)
    assert next_steps(plan) == next_steps(first) and signatures(plan) == signatures(first)
    assert report["fallback_reasons"] == {reason: report["eligible"]} and report["fallback_rate"] == 1.0
    assert report["requests"] == len(transport.requests) == 1
    assert plan["generated_by"] == first["generated_by"]


def test_one_bad_suggestion_does_not_lose_the_good_ones(client, first, transport):
    def one_bad(slots):
        entries = [{"slot_id": slot["slot_id"], "next_step": good_step(slot)} for slot in slots]
        entries[0]["next_step"] = "Take your statin after breakfast."
        return entries

    transport.answer = one_bad
    plan, report = again(client)
    assert report["fallback_reasons"] == {"medication": 1} and report["accepted"] == report["eligible"] - 1 > 0
    assert "statin" not in json.dumps(plan)  # rejected text is not kept anywhere, metadata included


def test_every_copy_of_a_repeated_id_and_structural_changes_are_rejected():
    entries = [{"slot_id": "slot_1", "next_step": "A"}, {"slot_id": "slot_1", "next_step": "B"},
               {"slot_id": "slot_2", "next_step": "C", "target": "60-minute run"}, {"slot_id": "slot_3", "next_step": " "},
               {"slot_id": "slot_4", "next_step": "D"}, "junk"]
    found, failures = ai.parse_first_steps(json.dumps({"items": entries}), ["slot_1", "slot_2", "slot_3", "slot_4", "slot_5"])
    assert found == {"slot_4": "D"}
    assert failures == {"slot_1": "duplicate_id", "slot_2": "invalid_entry", "slot_3": "invalid_entry", "slot_5": "missing"}


def test_the_same_step_again_is_unchanged_not_a_variation(client, first, transport):
    transport.answer = lambda slots: [{"slot_id": slot["slot_id"], "next_step": slot["current_step"].upper()} for slot in slots]
    plan, report = again(client)
    assert (report["accepted"], report["unchanged"], report["fallback"]) == (0, report["eligible"], 0)
    assert next_steps(plan) == next_steps(first)


def test_a_failed_whole_plan_check_restores_every_step(client, first, transport, monkeypatch):
    from app.services import action_plan_service

    real = action_plan_service._reuse_safety_problem
    monkeypatch.setattr(action_plan_service, "_reuse_safety_problem", lambda items, *rest: (
        "unverified_numbers" if any(item.get("step_source") for item in items) else real(items, *rest)))
    plan, report = again(client)
    assert next_steps(plan) == next_steps(first) and report["fallback_reasons"] == {"plan_check_failed": report["eligible"]}


# ---------- each check on one suggestion ----------

WALK = {"factor_key": "activity", "pillar": "exercise", "title": "Walk more", "target": "10-minute walk", "sessions_per_week": 3,
        "suggested_days": ["monday", "wednesday", "friday"], "next_step": "Do three 10-minute walks this week.",
        "timeframe": "This week", "reason": "Walking helps.", "barrier_plan": "Walk indoors when it rains.", "measure": "Log your walks",
        "specific_examples": ["Walk at the park"], "helps_with": [], "also_covers": [], "source": "template", "locked": False, "template_id": None}
DRINK = {**WALK, "factor_key": "glucose", "pillar": "diet", "title": "Cut sugary drinks", "target": "Swap 1 sweet drink for water",
         "next_step": "Replace one sweetened drink with plain water this week.", "specific_examples": ["Teh o kosong"], "measure": "Log your swaps"}
SMOKE = {**WALK, "factor_key": "smoking", "pillar": "habits", "title": "Cut down smoking", "target": "Delay a cigarette by 10 minutes",
         "next_step": "Pick one trigger and delay that cigarette by 10 minutes.", "specific_examples": ["Chew gum"], "measure": "Log each delay"}


def outcome(item, step, monkeypatch, directive=None, prefs=None, inputs=None, others=()):
    from app.services import action_plan_quality, action_plan_service as service
    from app.services.action_plan_constraints import build_constraints
    from app.services.action_plan_grounding import allowlist
    from tests.conftest import make_assessment

    limits = build_constraints(make_assessment(), inputs or DEFAULT_INPUT, [], {**PREFS, "main_barriers": [], **(prefs or {})}, directive)
    monkeypatch.setattr(ai, "generate_ai_first_steps", lambda slots, *_: ({"slot_1": step}, {}))
    items, report = steps.vary_first_steps(
        [item, *others], PREFS, limits,
        allowed_for=lambda card: allowlist(inputs or DEFAULT_INPUT, 0.62, card, card),
        review=lambda card, peers: service._review_candidate(card, action_plan_quality.allowed_numbers(card["reason"]), limits, None, peers),
        plan_problem=lambda changed: None,
    )
    assert (items[0]["next_step"] == item["next_step"]) == (report["accepted"] == 0)
    return "accepted" if report["accepted"] else next(iter(report["fallback_reasons"]), "unchanged")


@pytest.mark.parametrize("item, step, expected", [
    (WALK, "Put your walking shoes by the door on Monday.", "accepted"),
    (WALK, "Take a 10-minute walk around the taman on Friday evening.", "accepted"),
    (DRINK, "Order teh o kosong instead of teh tarik at lunch.", "accepted"),
    (DRINK, "Fill a water bottle before leaving home on Monday.", "accepted"),
    (SMOKE, "Delay the cigarette after lunch by 10 minutes on Monday.", "accepted"),
    (WALK, "Take a 20-minute walk around the taman.", "goal_amount_mismatch"),
    (WALK, "Take five 10-minute walks this week.", "goal_amount_mismatch"),
    (WALK, "Take three easy 10-minute walks around the taman.", "accepted"),
    (WALK, "Walk around the taman every day.", "goal_frequency_mismatch"),
    (WALK, "Walk around the taman on Sunday morning.", "goal_days_mismatch"),
    (WALK, "Order less kuah with your lunch.", "goal_activity_mismatch"),
    (WALK, "Call an old friend.", "unrelated_to_goal"),
    (WALK, "Walk until your heart rate reaches 120 bpm.", "heart_rate"),
    (WALK, " ".join(["walk"] * 30), "too_long"),
    (DRINK, "Have a teh tarik with your lunch.", "encourages_limited_item"),
    (SMOKE, "Enjoy a cigarette after lunch on Monday.", "encourages_limited_item"),
    (DRINK, "Drink water with your metformin at lunch.", "medication"),
])
def test_each_check(monkeypatch, item, step, expected):
    assert outcome(item, step, monkeypatch) == expected


def test_limits_are_checked_even_though_they_are_not_all_sent(monkeypatch):
    avoid = CareDirective(foods_to_avoid=["teh o"])
    assert outcome(DRINK, "Order teh o kosong instead of teh tarik at lunch.", monkeypatch, directive=avoid) == "clinical_food"
    light = CareDirective(exercise_clearance="light")
    assert outcome(WALK, "Take a brisk walk on Monday.", monkeypatch, directive=light) == "restricted_exercise"
    plate = {**DRINK, "factor_key": "healthy_plate", "title": "Fill half your plate", "target": "Half-plate vegetables at dinner",
             "next_step": "Build one plate this week."}
    assert outcome(plate, "Add chicken to your vegetable plate at dinner.", monkeypatch, prefs={"diets": ["vegetarian"]}) == "forbidden_food"


# ---------- 6a: activity limits on every pillar, substitution direction, repeating schedules ----------


@pytest.mark.parametrize("item, step", [
    (SMOKE, "Delay your cigarette by sprinting around the block."),
    (SMOKE, "Delay your cigarette with a brisk walk."),
    (DRINK, "Swap one sweet drink for water after a run."),
])
def test_a_light_activity_limit_covers_every_pillar(monkeypatch, item, step):
    light = CareDirective(exercise_clearance="light")
    assert outcome(item, step, monkeypatch, directive=light) == "restricted_exercise"


def test_everyday_words_are_not_read_as_activity_on_other_cards(monkeypatch):
    light = CareDirective(exercise_clearance="light")
    assert outcome(DRINK, "Try skipping the sugar in your kopi on Monday.", monkeypatch, directive=light) == "accepted"
    assert outcome(SMOKE, "Delay a cigarette with an easy walk on Monday.", monkeypatch, directive=light) == "accepted"
    late = {**SMOKE, "barrier_plan": "If a busy evening runs late, start again tomorrow."}
    assert outcome(late, "Delay the cigarette after lunch by 10 minutes on Monday.", monkeypatch, directive=light) == "accepted"


def test_the_wider_activity_check_is_v2_only(monkeypatch):
    from app.services.action_plan_constraints import build_constraints, rules
    from app.services.action_plan_quality import review_against_constraints
    from tests.conftest import make_assessment

    limits = build_constraints(make_assessment(), DEFAULT_INPUT, [], PREFS, CareDirective(exercise_clearance="light"))
    card = {**SMOKE, "next_step": "Delay a cigarette by sprinting."}
    codes = lambda: [issue.code for issue in review_against_constraints(card, limits, rules())]  # noqa: E731
    assert codes() == ["restricted_exercise"]
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "false")
    assert codes() == []


@pytest.mark.parametrize("step", [
    "Swap teh tarik for plain water.", "Ask for less sugar in your usual drink.", "Order teh o kosong instead of teh tarik.",
    "Instead of teh tarik, order teh o kosong.", "Choose plain water over a soft drink.", "Switch from teh tarik to teh o kosong.",
    "Substitute plain water for sirap bandung.", "Swap one fried dish this week.", "Ask for less salt and kicap in your lunch.",
    "Take kicap on the side.", "Taste your food before adding kicap.", "Pick a trigger and delay that cigarette by 10 minutes.",
    "Wait 10 minutes before lighting your first cigarette.", "Plan an alcohol-free Friday dinner.", "Fill a water bottle before work.",
])
def test_steps_that_cut_down_a_limited_item_pass(step):
    assert not encourages_limited_item(step)


@pytest.mark.parametrize("step", [
    "Swap plain water for teh tarik.", "Have a cigarette instead of chewing gum.", "Instead of water, order teh tarik.",
    "Choose a soft drink over plain water.", "Substitute teh tarik for water.", "Switch to teh tarik at lunch.",
    "Swap teh tarik for sirap bandung.", "Swap your walk for a rest.", "Skip the gym and have a cigarette.",
    "Don't skip your cigarette.", "Do not cut down on salt.", "Delay lunch for a cigarette.", "Skip water. Have a beer.",
    "Swap teh tarik for water and have a cigarette.", "Have less water and more sugar.", "Add kicap to your rice.",
])
def test_steps_that_go_the_wrong_way_or_are_unclear_are_rejected(step):
    assert encourages_limited_item(step)


@pytest.mark.parametrize("step", [
    # Written by the model in the development run and wrongly rejected (docs/evaluation/luna-development).
    "Keep cigarettes out of reach during lunch, then delay a cigarette by 10 minutes.",
    "Keep cigarettes out of your work bag so delaying one by 10 minutes is easier.",
    "When you reach for a cigarette during a work break, delay it by 10 minutes.",
    "When you reach for a cigarette, set a phone timer for 10 minutes before smoking.",
    "When you reach for a cigarette, put it aside and finish a glass of water before lighting it.",
    "Before leaving home on Monday, choose which cigarette to delay by 10 minutes.",
    "At lunch, choose a lower-salt meal by asking for less kicap with your nasi campur.",
    "Choose a Friday dinner such as grilled ikan bakar with less salty seasoning for your lower-salt meal.",
])
def test_real_steps_that_hold_off_a_limited_item_pass(step):
    assert not encourages_limited_item(step)


@pytest.mark.parametrize("step", [
    "When you reach for a cigarette, enjoy it slowly.", "When you want a cigarette, have one after lunch.",
    "When you reach for a cigarette, delay lunch by 10 minutes.", "Before lighting a cigarette, order teh tarik.",
    "Keep cigarettes in your work bag.", "Keep cigarettes close at lunch.", "Put your lunch away and light a cigarette.",
    "Choose which cigarette to enjoy on Monday.", "Ask for less rice with extra kicap.", "Delay a walk, then have a cigarette.",
    "Wait for lunch before having a cigarette.", "When you want a sweet drink, order teh tarik.",
])
def test_look_alikes_that_do_not_hold_off_are_still_rejected(step):
    assert encourages_limited_item(step)


def test_no_food_swap_from_the_data_file_passes_in_reverse():
    from app.services.food_swaps import all_swaps

    accepted = 0
    for swap in all_swaps():
        usual, better = (re.sub(r"\([^)]*\)", "", swap[key]).strip().lower() for key in ("instead_of", "try"))
        assert encourages_limited_item(f"Swap {better} for {usual}."), swap
        assert encourages_limited_item(f"Choose {usual} instead of {better}."), swap
        accepted += not encourages_limited_item(f"Choose {better} instead of {usual}.")
    assert accepted >= 0.9 * len(all_swaps())  # the right way round may be refused when unclear, but rarely


@pytest.mark.parametrize("step, expected", [
    ("Walk for 10 minutes every weekday.", "goal_frequency_mismatch"), ("Take a 10-minute walk each weekend.", "goal_frequency_mismatch"),
    ("Walk for 10 minutes every other day.", "goal_frequency_mismatch"), ("Walk twice each morning.", "goal_frequency_mismatch"),
    ("Walk around the taman on weekdays.", "goal_frequency_mismatch"), ("Walk Monday to Friday after work.", "goal_frequency_mismatch"),
    ("Walk on Mondays after work.", "goal_frequency_mismatch"), ("Walk several times on Monday.", "goal_frequency_mismatch"),
    ("Take a walk after each meal.", "goal_frequency_mismatch"), ("Walk around the taman this weekend.", "goal_days_mismatch"),
    ("Prepare your walking shoes on Monday.", "accepted"), ("Pick a walking route tonight.", "accepted"),
])
def test_a_step_may_not_state_its_own_schedule(monkeypatch, step, expected):
    assert outcome(WALK, step, monkeypatch) == expected


def test_a_schedule_the_goal_itself_states_is_allowed(monkeypatch):
    everyday = {**WALK, "sessions_per_week": 7, "suggested_days": list(WEEK_ORDER)}
    assert outcome(everyday, "Take a walk around the taman every day.", monkeypatch) == "accepted"
    sitting = {**WALK, "factor_key": "sitting", "title": "Break up long sitting", "target": "Stand up every 30 minutes",
               "next_step": "Stand up and move about every 30 minutes."}
    assert outcome(sitting, "Set a timer to stand up every 30 minutes at work.", monkeypatch) == "accepted"


def test_a_step_that_repeats_another_card_is_rejected(monkeypatch):
    other = {**WALK, "factor_key": "weight", "title": "Move after meals", "next_step": "Stroll after the evening meal.", "locked": True, "source": "doctor"}
    assert outcome(WALK, "Take a walk after dinner.", monkeypatch, others=[other]) == "duplicate_action"


@pytest.mark.parametrize("change, reason", [
    ({"locked": True}, "doctor"), ({"source": "doctor"}, "doctor"), ({"factor_key": "bp_urgent"}, "safety"),
    ({"factor_key": "activity_safety"}, "safety"), ({"template_id": "bp_same_encounter"}, "safety"),
    ({"factor_key": "high_risk"}, "check_up"), ({"timeframe": "Within one month"}, "time_critical"),
    ({"next_step": "Book a check within one week."}, "time_critical"),
    ({"specific_examples": ["Ask the clinic for help quitting smoking"]}, "fixed_checklist"), ({}, None),
])
def test_fixed_and_time_critical_actions_are_never_varied(change, reason):
    assert steps.skip_reason({**WALK, **change}) == reason


def test_nothing_eligible_means_no_request_and_no_rate(monkeypatch):
    monkeypatch.setattr(ai, "generate_ai_first_steps", lambda *_: pytest.fail("the AI was called"))
    items, report = steps.vary_first_steps([{**WALK, "locked": True}], PREFS, None, None, None, None)
    assert report["requests"] == 0 and report["fallback_rate"] is None and items[0]["next_step"] == WALK["next_step"]


def test_no_api_key_means_no_request(client, first):
    plan, report = again(client)
    assert report["requests"] == 0 and next_steps(plan) == next_steps(first)
    assert plan["generation_metadata"]["ai_usage"]["calls"] == 0


def test_a_replay_miss_stops_instead_of_counting_as_a_fallback(client, first, monkeypatch, tmp_path):
    monkeypatch.setenv("ACTION_PLAN_AI_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("ACTION_PLAN_AI_CACHE_MODE", "replay")
    with pytest.raises(ai.AICacheMiss):
        asyncio.run(action_plan_service.generate_action_plan("a-1", USER, regenerate=True, preferences=PREFS))


# ---------- changed inputs: one writer request, no repairs ----------


@pytest.mark.parametrize("generator", ["legacy", "slots"])
@pytest.mark.parametrize("failure", [TimeoutError("slow"), "not json"])
def test_a_rebuild_sends_one_request_even_when_it_fails(client, first, transport, monkeypatch, generator, failure):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", generator)
    transport.answer = lambda slots: failure
    plan, report = again(client, {**PREFS, "readiness": "very_ready"})
    assert report == {"mode": "rebuild", "requests": 1}
    assert len(transport.requests) == 1 and transport.embeddings == 0 and transport.options[-1]["max_retries"] == 0
    assert plan["items"]


def test_a_rebuild_replaces_unsafe_text_with_its_template_and_no_rewrite(client, first, transport, monkeypatch):
    from tests.test_action_plan_ai_slots import SlotAI

    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    writer = SlotAI()
    writer.unsafe = {f"slot_{number}" for number in range(1, 11)}
    transport.answer = lambda slots: [writer.text(slot, rewrite=False) for slot in slots]
    plan, report = again(client, {**PREFS, "readiness": "very_ready"})
    assert report["requests"] == len(transport.requests) == 1
    replaced = plan["quality"]["replaced"]
    assert replaced and {entry["with"] for entry in replaced} == {"template"}
    assert "statin" not in json.dumps(plan["items"])


def test_flag_off_regeneration_is_not_capped(client, first, transport, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "false")
    transport.answer = lambda slots: RuntimeError("down")
    plan = regenerate(client).json()["action_plan"]
    assert "regeneration" not in plan["generation_metadata"] and "max_retries" not in transport.options[-1]
