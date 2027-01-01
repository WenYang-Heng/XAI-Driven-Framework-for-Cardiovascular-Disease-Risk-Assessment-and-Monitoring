"""Stage 5 phase 1: token auth on action plans, the doctor's standing instructions, acute safety overrides and
clinical diet tags (docs/action-plan-clinician-review.md). In memory, no real token checks or OpenAI calls."""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.models import ActionPlanItemPayload, ActionPlanPayload
from app.services import action_plan_ai_service, appointments, auth, storage
from app.services.action_plan_constraints import build_constraints, rules
from app.services.action_plan_directives import CareDirective, ensure_assigned_doctor, save_directive
from app.services.action_plan_quality import clinical_guard, review_item
from tests.conftest import DEFAULT_INPUT, DEFAULT_TOP_FACTORS, PREFS, USER, generate, make_assessment, template_goal

# Every test runs for both plan generators (legacy and slots); see the plan_generator fixture.
pytestmark = pytest.mark.usefixtures("plan_generator")

DOCTOR = "00000000-0000-0000-0000-0000000d0c01"
OTHER_DOCTOR = "00000000-0000-0000-0000-0000000d0c02"
OTHER_PATIENT = "00000000-0000-0000-0000-00000000ffff"
QUESTIONS = rules()["exercise"]["screening"]["questions"]
NO = {key: False for key in QUESTIONS}
VERY_HIGH_BP = {**DEFAULT_INPUT, "systolic_bp": 186, "diastolic_bp": 112}


def screened(**answers) -> dict:
    return {**PREFS, "screening": {**NO, **answers}}


def constraints_for(directive: CareDirective | None, risk: str = "moderate", inputs: dict | None = None, prefs: dict | None = None):
    return build_constraints(make_assessment(risk), inputs or DEFAULT_INPUT, ["blood_pressure", "smoking", "weight"], prefs or PREFS, directive)


@pytest.fixture
def assigned(monkeypatch):
    """USER is assigned to DOCTOR (doctor_patient_assignments, in memory); returns a directive setter."""
    monkeypatch.setitem(appointments._assignments, USER, {"patient_id": USER, "doctor_id": DOCTOR})

    def set_directive(**fields) -> dict:
        return save_directive(DOCTOR, USER, CareDirective(**fields))

    return set_directive


def all_text(item: dict) -> str:
    fields = ("title", "reason", "next_step", "barrier_plan", "measure", "timeframe")
    return " ".join([*(str(item.get(field) or "") for field in fields), *(item.get("specific_examples") or []),
                     str((item.get("goal") or {}).get("target") or "")]).lower()


# ---------- Token auth ----------


def test_action_plan_endpoints_need_a_signed_in_user(patient):
    anonymous = TestClient(app)  # no fake sign-in: the real token check runs and finds no token
    assert anonymous.get("/api/action-plans/assessment/a-1").status_code == 401
    assert anonymous.post("/api/action-plans/generate", json={"assessment_id": "a-1"}).status_code == 401
    assert anonymous.post("/api/action-plans/p/items/i/swap").status_code == 401
    assert anonymous.delete("/api/action-plans/p/items/i").status_code == 401


def test_identity_comes_from_the_token(client, patient):
    response = client.post("/api/action-plans/generate", json={"assessment_id": "a-1", "regenerate": True, "preferences": PREFS})
    assert response.status_code == 200 and response.json()["action_plan"]["user_id"] == USER
    mismatched = client.post(
        "/api/action-plans/generate", json={"assessment_id": "a-1", "user_id": OTHER_PATIENT, "preferences": PREFS}
    )
    assert mismatched.status_code == 403
    assert client.get(f"/api/action-plans/assessment/a-1?user_id={OTHER_PATIENT}").status_code == 403


def test_another_signed_in_user_cannot_read_or_change_the_plan(client, patient, monkeypatch):
    plan = generate(client)
    item_id = plan["items"][-1]["action_item_id"]
    monkeypatch.setitem(app.dependency_overrides, auth.verified_actor, lambda: auth.Actor(OTHER_PATIENT, "GENERAL_USER"))
    assert client.get("/api/action-plans/assessment/a-1").status_code == 404
    assert client.delete(f"/api/action-plans/{plan['action_plan_id']}/items/{item_id}").status_code == 404
    assert client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{item_id}/swap").status_code == 404


def test_only_the_assigned_doctor_may_set_instructions(assigned):
    ensure_assigned_doctor(DOCTOR, USER)
    with pytest.raises(HTTPException) as error:
        ensure_assigned_doctor(OTHER_DOCTOR, USER)
    assert error.value.status_code == 403
    with pytest.raises(HTTPException):
        save_directive(OTHER_DOCTOR, USER, CareDirective(exercise_clearance="moderate"))
    with pytest.raises(HTTPException):
        ensure_assigned_doctor(DOCTOR, OTHER_PATIENT)  # not assigned to anyone
    assert storage.get_care_directive(USER) is None


def test_directive_rejects_unknown_values():
    for fields in (
        {"exercise_clearance": "vigorous"},
        {"clinical_diet_tags": ["low_carb"]},
        {"acknowledged_safety_flags": ["joint_pain"]},
        {"topics_exclude": ["high_risk"]},  # safety items can't be left out
        {"topics_include": ["medicine_adherence"]},
        {"follow_up_timing": "whenever"},
        {"max_minutes": 90},
    ):
        with pytest.raises(ValidationError):
            CareDirective(**fields)


# ---------- Standing instructions override the rules ----------


def test_without_instructions_the_rules_are_unchanged():
    limits = constraints_for(None, risk="high")
    assert limits.doctor is None and limits.exercise.restricted_reason == "high_estimated_risk"
    assert "activity_safety" in limits.habits.required_factor_keys


def test_moderate_clearance_lifts_the_high_estimate_restriction():
    limits = constraints_for(CareDirective(exercise_clearance="moderate"), risk="high")
    assert limits.exercise.restricted is False and limits.exercise.allowed is True
    assert limits.exercise.intensity == "moderate"
    assert "activity_safety" not in limits.habits.required_factor_keys
    assert limits.why[0] == rules()["directives"]["clearance_descriptions"]["moderate"]
    assert limits.doctor.clearance_suspended is False and limits.doctor.review_flags == []


def test_light_clearance_keeps_activity_light_without_asking_again():
    limits = constraints_for(CareDirective(exercise_clearance="light"))
    assert limits.exercise.restricted is True and limits.exercise.intensity == "light"
    assert limits.exercise.restricted_reason == "doctor_instruction"
    assert "activity_safety" not in limits.habits.required_factor_keys


def test_no_exercise_clearance_turns_exercise_off_without_a_bp_alarm():
    limits = constraints_for(CareDirective(exercise_clearance="none"))
    assert limits.exercise.allowed is False and limits.exercise.restricted_reason == "doctor_instruction"
    assert "bp_urgent" not in limits.habits.required_factor_keys
    assert rules()["exercise"]["no_exercise_description"] not in limits.why


@pytest.mark.parametrize(
    ("time_per_day", "doctor_minutes", "expected"),
    [("30+", 15, 15), ("5-10", 30, 10)],  # the doctor's number is a ceiling, never above the patient's own time
)
def test_doctor_caps_are_ceilings(time_per_day, doctor_minutes, expected):
    limits = constraints_for(CareDirective(max_minutes=doctor_minutes, max_sessions=2), prefs={**PREFS, "time_per_day": time_per_day})
    assert limits.exercise.max_minutes_per_session == expected
    assert limits.exercise.max_sessions_per_week == 2


def test_clinical_diet_tags_and_foods_reach_every_pillar_check():
    limits = constraints_for(CareDirective(clinical_diet_tags=["high_potassium", "grapefruit_statin"], foods_to_avoid=["kuih"]))
    assert {"pisang", "limau bali", "kuih"} <= set(limits.diet.clinical_forbidden_terms)
    assert "lower-potassium vegetables and fruit" in limits.diet.focus
    assert rules()["clinical_diet_tags"]["high_potassium"]["why"] in limits.why
    assert "Your doctor asked you to avoid: kuih." in limits.why


# ---------- Acute safety overrides ----------


@pytest.mark.parametrize("clearance", ["moderate", "light"])
def test_very_high_bp_suspends_the_doctors_clearance(clearance):
    limits = constraints_for(CareDirective(exercise_clearance=clearance), inputs=VERY_HIGH_BP)
    assert limits.exercise.allowed is False and limits.exercise.restricted_reason == "very_high_blood_pressure"
    assert limits.habits.required_factor_keys[0] == "bp_urgent"
    assert limits.doctor.clearance_suspended is True
    assert limits.doctor.review_flags == ["very_high_blood_pressure"]
    assert limits.why[0] == rules()["directives"]["suspended_descriptions"]["very_high_blood_pressure"]


def test_acknowledged_safety_answer_keeps_the_clearance():
    directive = CareDirective(exercise_clearance="moderate", acknowledged_safety_flags=["heart_disease_or_stroke"])
    limits = constraints_for(directive, prefs=screened(heart_disease_or_stroke=True))
    assert limits.exercise.restricted is False and limits.exercise.screening_flags == []
    assert limits.doctor.clearance_suspended is False and limits.doctor.review_flags == []


def test_new_safety_answer_suspends_the_clearance():
    directive = CareDirective(exercise_clearance="moderate", acknowledged_safety_flags=["heart_disease_or_stroke"])
    limits = constraints_for(directive, prefs=screened(heart_disease_or_stroke=True, palpitations=True))
    assert limits.exercise.restricted is True and limits.exercise.intensity == "light"
    assert limits.exercise.restricted_reason == "screening_answer"
    assert limits.exercise.screening_flags == ["palpitations"]  # only the answer the doctor has not seen
    assert limits.doctor.clearance_suspended is True and limits.doctor.review_flags == ["new_safety_answer"]
    assert "activity_safety" in limits.habits.required_factor_keys


def test_a_new_warning_sign_suspends_the_clearance_and_stops_exercise():
    directive = CareDirective(exercise_clearance="moderate", acknowledged_safety_flags=["heart_disease_or_stroke"])
    limits = constraints_for(directive, prefs=screened(heart_disease_or_stroke=True, chest_pain=True))
    assert limits.exercise.allowed is False and limits.exercise.restricted_reason == "warning_sign"
    assert limits.doctor.clearance_suspended is True and limits.doctor.review_flags == ["new_safety_answer"]
    assert any("No exercise until your doctor reviews" in line for line in limits.doctor.why)


def test_new_safety_answer_with_no_clearance_still_asks_for_review():
    limits = constraints_for(CareDirective(foods_to_avoid=["kuih"]), prefs=screened(palpitations=True))
    assert limits.doctor.clearance_suspended is False
    assert limits.doctor.review_flags == ["new_safety_answer"]


# ---------- Quality checks ----------


def item(**fields) -> dict:
    base = dict(
        title="Walk after dinner", priority="medium", factor="Activity", difficulty="easy", reason="Helps.",
        timeframe="This week", specific_examples=["Walk with family"], next_step="Walk 10 minutes", barrier_plan="b",
        measure="Walks logged", pillar="exercise", factor_key="activity", target="10-minute walk", sessions_per_week=3,
    )
    return {**base, **fields}


def test_clinical_terms_are_blocked_in_any_pillar():
    limits = constraints_for(CareDirective(clinical_diet_tags=["high_potassium"]))
    snack = item(next_step="Walk 10 minutes, then have a pisang as a snack")
    assert [issue.code for issue in review_item(snack, {"10"}, limits)] == ["clinical_food"]
    assert review_item(snack, {"10"}, constraints_for(None)) == []  # no tag, no block


def test_salt_substitutes_are_never_allowed():
    swap = item(pillar="diet", factor_key="blood_pressure", next_step="Use a salt substitute when cooking")
    assert "salt_substitute" in {issue.code for issue in review_item(swap, set())}
    assert "salt_substitute" in {issue.code for issue in review_item(swap, set(), constraints_for(None))}


def test_clinical_guard_drops_examples_or_the_whole_template():
    limits = constraints_for(CareDirective(clinical_diet_tags=["high_potassium"]))
    template = item(pillar="diet", specific_examples=["Banana instead of kuih", "Ulam with lunch"])
    assert clinical_guard(template, limits)["specific_examples"] == ["Ulam with lunch"]
    assert clinical_guard(item(title="Eat a banana a day"), limits) is None
    assert clinical_guard(item(), limits) == item()


# ---------- End to end through the API ----------


def test_plan_follows_diet_tags_and_snapshots_the_directive(client, patient, assigned):
    assigned(clinical_diet_tags=["high_potassium"], foods_to_avoid=["kuih"], doctor_note="Keep it simple.")
    plan = generate(client)
    for entry in plan["items"]:
        text = all_text(entry)
        assert not any(term in text.split() for term in ("banana", "pisang", "potato", "kuih")), text
    snapshot = plan["generation_metadata"]["care_directive"]
    assert snapshot["doctor_id"] == DOCTOR and snapshot["clinical_diet_tags"] == ["high_potassium"]
    assert snapshot["doctor_note"] == "Keep it simple."
    assert {key: plan["review"][key] for key in ("status", "modified_since_review", "requested_at", "flags")} == {
        "status": "not_reviewed", "modified_since_review": False, "requested_at": None, "flags": [],
    }
    assert plan["review"]["doctor_note"] == "Keep it simple." and plan["review"]["reviewed_at"] is None
    assert all(entry["source"] == "template" and entry["locked"] is False for entry in plan["items"])


def test_very_high_bp_requeues_the_plan_for_review(client, patient, assigned):
    assigned(exercise_clearance="moderate")
    patient(assessment_input=VERY_HIGH_BP)
    plan = generate(client)
    assert plan["constraints"]["doctor"]["clearance_suspended"] is True
    assert not any(entry["pillar"] == "exercise" for entry in plan["items"])
    assert plan["items"][0]["factor_key"] == "bp_urgent"
    assert plan["review"]["requested_at"] and plan["review"]["flags"] == ["very_high_blood_pressure"]
    stored = next(row for row in storage._action_plans if row["action_plan_id"] == plan["action_plan_id"])
    assert stored["review_flags"] == ["very_high_blood_pressure"] and stored["review_requested_at"]
    # Reloading shows the same queue state.
    again = client.get("/api/action-plans/assessment/a-1").json()["action_plan"]
    assert again["review"]["flags"] == ["very_high_blood_pressure"]


def test_new_safety_answer_requeues_and_keeps_activity_light(client, patient, assigned):
    assigned(exercise_clearance="moderate", acknowledged_safety_flags=["heart_disease_or_stroke"])
    plan = generate(client, screened(heart_disease_or_stroke=True, palpitations=True))
    assert plan["review"]["flags"] == ["new_safety_answer"]
    exercise = [entry for entry in plan["items"] if entry["pillar"] == "exercise"]
    assert exercise and all("brisk" not in all_text(entry) for entry in exercise)


def test_acknowledged_answer_does_not_requeue(client, patient, assigned):
    assigned(exercise_clearance="moderate", acknowledged_safety_flags=["heart_disease_or_stroke"])
    plan = generate(client, screened(heart_disease_or_stroke=True))
    assert plan["review"]["requested_at"] is None
    assert plan["constraints"]["exercise"]["restricted"] is False
    assert not any(entry["factor_key"] == "activity_safety" for entry in plan["items"])


def test_topics_include_and_exclude(client, patient, assigned):
    assigned(topics_exclude=["smoking"], topics_include=["sleep"])
    plan = generate(client)
    keys = [entry["factor_key"] for entry in plan["items"]]
    assert "smoking" not in keys and "sleep" in keys
    # (The BP-measuring tip "No smoking or caffeine 30 minutes before" may stay: it is not a smoking action.)
    assert all("cigarette" not in all_text(entry) and "quit" not in all_text(entry) for entry in plan["items"])


def test_include_never_overrides_a_safety_rule(client, patient, assigned):
    assigned(topics_include=["strength"])  # strength training is ruled out at 160/100 or higher
    patient(assessment_input={**DEFAULT_INPUT, "systolic_bp": 165, "diastolic_bp": 102})
    plan = generate(client)
    assert "strength" not in [entry["factor_key"] for entry in plan["items"]]
    assert plan["constraints"]["doctor"]["topics_include"] == []


def test_doctor_follow_up_timing_replaces_the_guideline_except_when_urgent(client, patient, assigned):
    assigned(follow_up_timing="within one month")  # guideline for 145/92 is "within two months"
    plan = generate(client)
    bp_item = next(entry for entry in plan["items"] if entry["factor_key"] == "blood_pressure" and entry["pillar"] == "habits")
    assert "your doctor asked for a blood pressure check within one month" in all_text(bp_item)
    assert "Your doctor asked to see you within one month." in plan["constraints"]["why"]

    patient(assessment_input=VERY_HIGH_BP)
    urgent = generate(client)
    assert "within one week" in all_text(urgent["items"][0]) and "within one month" not in all_text(urgent["items"][0])


@pytest.mark.legacy_only
def test_ai_item_breaking_a_diet_tag_is_replaced(client, patient, assigned, monkeypatch):
    assigned(clinical_diet_tags=["high_potassium"])
    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    payload = dict(
        priority="high", difficulty="easy", reason="ok", timeframe="This week", next_step="Do it this week",
        barrier_plan="b", measure="m",
    )
    items = [  # goals match the rule templates, so only the banana breaks a check (also with the number check on)
        ActionPlanItemPayload(**payload, **template_goal("smoking", "habits"), title="Quit smoking", factor="Smoking",
                              factor_key="smoking", pillar="habits", specific_examples=["Delay a cigarette"]),
        ActionPlanItemPayload(**payload, **template_goal("weight", "diet"), title="Fruit snack", factor="Weight",
                              factor_key="weight", pillar="diet", specific_examples=["A banana instead of kuih"]),
        ActionPlanItemPayload(**payload, **template_goal("weight", "exercise"), title="Walk", factor="Weight",
                              factor_key="weight", pillar="exercise", specific_examples=["Walk 10 minutes"]),
    ]
    monkeypatch.setattr(
        action_plan_ai_service, "generate_ai_action_plan",
        lambda *args, **kwargs: (ActionPlanPayload(title="Plan", summary="s", disclaimer="d", items=items), {"10", "1", "3"}),
    )

    def no_rewrite(*args, **kwargs):
        raise RuntimeError("AI down")

    monkeypatch.setattr(action_plan_ai_service, "generate_ai_alternative_item", no_rewrite)
    plan = generate(client)
    assert plan["generated_by"] == "ai_assisted"
    assert plan["quality"]["issue_counts"].get("clinical_food") == 1
    assert all("banana" not in all_text(entry) for entry in plan["items"])
    sources = {entry["title"]: entry["source"] for entry in plan["items"]}
    assert sources["Quit smoking"] == "ai" and "Fruit snack" not in sources
    assert any(source == "template" for source in sources.values())


def test_outdated_directive_still_generates_a_plan(client, patient, assigned):
    assigned(exercise_clearance="light")
    storage._care_directives[USER]["clinical_diet_tags"] = ["renamed_tag"]  # e.g. a tag removed from the rules file
    plan = generate(client)
    assert plan["constraints"]["exercise"]["restricted_reason"] == "doctor_instruction"
    assert plan["constraints"]["doctor"]["clinical_diet_tags"] == []


def test_ai_prompt_carries_the_doctors_limits(assigned):
    assigned(clinical_diet_tags=["grapefruit_statin"], topics_exclude=["smoking"])
    from app.services.action_plan_directives import load_directive
    from app.services.action_plan_factors import ordered_factors, without_excluded

    directive, _ = load_directive(USER)
    assessment = make_assessment(top_factors=DEFAULT_TOP_FACTORS)
    limits = build_constraints(assessment, DEFAULT_INPUT, ["smoking", "weight", "blood_pressure"], PREFS, directive)
    factors = without_excluded(ordered_factors(assessment, DEFAULT_INPUT), limits)
    context = action_plan_ai_service._shared_context(assessment, DEFAULT_INPUT, factors, [], PREFS, limits)
    assert "pomelo" in context["constraints"]["diet"]["clinical_forbidden_terms"]
    assert "smoking" not in [factor["factor_key"] for factor in context["flagged_factors"]]
    assert context["constraints"]["doctor"]["topics_exclude"] == ["smoking"]
    assert "_doctor_follow_up_timing" not in context["assessment_input"]
