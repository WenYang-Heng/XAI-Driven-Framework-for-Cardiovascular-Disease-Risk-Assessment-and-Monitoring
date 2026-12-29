"""Stage 5 phase 2: clinician review and edits, locked doctor items, carry-over on regeneration and
"Ask my doctor to review" (docs/action-plan-clinician-review.md). In memory, fake sign-in, no OpenAI calls."""

import pytest

from app.main import app
from app.models import ActionPlanItemPayload
from app.services import action_plan_ai_service, appointments, auth, storage
from app.services.action_plan_constraints import build_constraints, rules
from app.services.action_plan_directives import CareDirective, save_directive
from app.services.action_plan_grounding import v2_enabled
from tests.conftest import DEFAULT_INPUT, PREFS, USER, generate, make_assessment, template_goal

# Every test runs for both plan generators (legacy and slots); see the plan_generator fixture.
pytestmark = pytest.mark.usefixtures("plan_generator")

DOCTOR = "00000000-0000-0000-0000-0000000d0c01"
OTHER_DOCTOR = "00000000-0000-0000-0000-0000000d0c02"
QUESTIONS = rules()["exercise"]["screening"]["questions"]
NO = {key: False for key in QUESTIONS}
VERY_HIGH_BP = {**DEFAULT_INPUT, "systolic_bp": 186, "diastolic_bp": 112}
BASE = "/api/clinician/action-plans"


def sign_in(monkeypatch, user_id: str, role: str = "GENERAL_USER") -> None:
    monkeypatch.setitem(app.dependency_overrides, auth.verified_actor, lambda: auth.Actor(user_id, role))


def as_doctor(monkeypatch, doctor_id: str = DOCTOR) -> None:
    sign_in(monkeypatch, doctor_id, "DOMAIN_EXPERT")


def as_patient(monkeypatch) -> None:
    sign_in(monkeypatch, USER)


@pytest.fixture
def doctors():
    """Two doctors set up for appointments (both accepting new patients); none assigned yet."""
    for doctor_id in (DOCTOR, OTHER_DOCTOR):
        appointments._ensure_doctor(doctor_id)
    appointments._doctors[OTHER_DOCTOR]["accepting_new_patients"] = False
    storage._profiles.append({"user_id": DOCTOR, "full_name": "Dr Aminah", "role": "DOMAIN_EXPERT"})
    yield
    storage._profiles[:] = [row for row in storage._profiles if row.get("user_id") != DOCTOR]


@pytest.fixture
def assigned(doctors):
    """USER is DOCTOR's patient."""
    appointments._assign(USER, DOCTOR)


def text(item: dict) -> str:
    fields = ("title", "reason", "next_step", "barrier_plan", "measure")
    return " ".join([*(str(item.get(field) or "") for field in fields), *(item.get("specific_examples") or [])]).lower()


def feedback(plan_id: str) -> list[dict]:
    return storage.item_feedback_for_plan(plan_id)


# ---------- Phase 1 edge cases (regression) ----------


def test_no_exercise_clearance_stays_off_with_a_new_safety_answer(client, patient, assigned):
    directive = CareDirective(exercise_clearance="none")
    limits = build_constraints(make_assessment(), DEFAULT_INPUT, ["blood_pressure"], {**PREFS, "screening": {**NO, "chest_pain": True}}, directive)
    assert limits.exercise.allowed is False and limits.exercise.restricted_reason == "doctor_instruction"
    assert limits.doctor.review_flags == ["new_safety_answer"] and limits.doctor.clearance_suspended is False

    save_directive(DOCTOR, USER, directive)
    plan = generate(client, {**PREFS, "screening": {**NO, "chest_pain": True}})
    assert not any(item["pillar"] == "exercise" for item in plan["items"])
    assert plan["review"]["flags"] == ["new_safety_answer"] and plan["review"]["requested_at"]


def test_diet_pillar_survives_food_limits_that_block_every_template(client, patient, assigned):
    blocked = ["vegetables", "vegetable", "fruit", "rice", "salt", "meal", "meals", "sweet drink", "water", "ulam", "kuah", "fried"]
    save_directive(DOCTOR, USER, CareDirective(foods_to_avoid=blocked, clinical_diet_tags=["fluid_restriction", "high_potassium"]))
    plan = generate(client)
    diet = [item for item in plan["items"] if item["pillar"] == "diet"]
    assert [item["title"] for item in diet] == ["Follow your doctor's food advice"]
    for item in plan["items"]:
        assert not any(word in text(item).split() for word in ("rice", "fruit", "ulam", "banana", "meal")), item["title"]


def test_fluid_limit_keeps_drink_tips_out(client, patient, assigned):
    patient(assessment_input={**DEFAULT_INPUT, "glucose_category": "well_above_normal"})
    save_directive(DOCTOR, USER, CareDirective(clinical_diet_tags=["fluid_restriction"]))
    plan = generate(client)
    assert any(item["pillar"] == "diet" for item in plan["items"])
    assert all("drink more" not in text(item) and "plenty of water" not in text(item) for item in plan["items"])


# ---------- Access ----------


def test_only_the_assigned_clinician_can_review(client, patient, assigned, monkeypatch):
    plan = generate(client)
    url = f"{BASE}/{plan['action_plan_id']}"
    as_patient(monkeypatch)
    assert client.get(BASE).status_code == 403  # not a clinician
    assert client.get(url).status_code == 403
    assert client.get(f"/api/clinician/patients/{USER}/care-directives").status_code == 403
    as_doctor(monkeypatch, OTHER_DOCTOR)
    assert client.get(url).status_code == 403  # a clinician, but not this patient's doctor
    assert client.put(f"/api/clinician/patients/{USER}/care-directives", json={"exercise_clearance": "light"}).status_code == 403
    as_doctor(monkeypatch)
    assert client.get(url).status_code == 200
    assert client.get(f"{BASE}/00000000-0000-0000-0000-000000000000").status_code == 404


def test_detail_shows_plan_inputs_drivers_and_instructions(client, patient, assigned, monkeypatch):
    save_directive(DOCTOR, USER, CareDirective(exercise_clearance="light"))
    plan = generate(client)
    as_doctor(monkeypatch)
    detail = client.get(f"{BASE}/{plan['action_plan_id']}").json()
    assert detail["patient"]["patient_id"] == USER
    assert detail["assessment_input"]["systolic_bp"] == 145
    assert detail["risk_factors"][0] == {"key": "smoking", "label": "Smoking", "detail": "Currently smokes.", "driver_rank": 1}
    assert detail["care_directive"]["exercise_clearance"] == "light"
    assert detail["latest_review"] is None
    assert all({"source", "locked"} <= set(item) for item in detail["action_plan"]["items"])


# ---------- Queue ----------


def queued_plan(plan_id: str, patient_id: str, requested_at: str, *, risk: str = "moderate", flags=None, suspended=False) -> dict:
    return {
        "action_plan_id": plan_id, "user_id": patient_id, "assessment_id": f"a-{plan_id}", "title": plan_id,
        "risk_category": risk, "review_status": "not_reviewed", "review_requested_at": requested_at,
        "review_flags": flags or ["patient_request"], "modified_since_review": False, "created_at": requested_at,
        "generation_metadata": {"constraints": {"exercise": {}, "doctor": {"clearance_suspended": suspended}}},
    }


def test_queue_puts_urgent_then_high_risk_then_oldest(client, doctors, monkeypatch):
    patients = [f"00000000-0000-0000-0000-00000000000{n}" for n in range(1, 6)]
    for patient_id in patients:
        appointments._assign(patient_id, DOCTOR)
    appointments._assign("00000000-0000-0000-0000-0000000000ff", OTHER_DOCTOR)
    storage._action_plans.extend([
        queued_plan("routine-old", patients[0], "2026-12-01T08:00:00+00:00"),
        queued_plan("routine-new", patients[1], "2026-12-05T08:00:00+00:00"),
        queued_plan("high", patients[2], "2026-12-06T08:00:00+00:00", risk="high"),
        queued_plan("suspended", patients[3], "2026-12-07T08:00:00+00:00", suspended=True),
        queued_plan("bp", patients[4], "2026-12-08T08:00:00+00:00", flags=["very_high_blood_pressure"]),
        queued_plan("other-doctors", "00000000-0000-0000-0000-0000000000ff", "2026-11-01T08:00:00+00:00", risk="high"),
        {**queued_plan("reviewed", patients[0], "2026-11-01T08:00:00+00:00"), "assessment_id": "a-other", "review_status": "reviewed"},
    ])
    as_doctor(monkeypatch)
    queue = client.get(BASE).json()["plans"]
    assert [entry["action_plan_id"] for entry in queue] == ["suspended", "bp", "high", "routine-old", "routine-new"]
    assert [entry["priority"] for entry in queue] == ["urgent", "urgent", "high_risk", "routine", "routine"]
    reviewed = client.get(f"{BASE}?status=reviewed").json()["plans"]
    assert [entry["action_plan_id"] for entry in reviewed] == ["reviewed"]
    assert client.get(f"{BASE}?status=everything").status_code == 422


def test_queue_shows_only_the_latest_plan_for_an_assessment(client, patient, assigned, monkeypatch):
    first = generate(client)
    client.post(f"/api/action-plans/{first['action_plan_id']}/request-review")
    second = generate(client)  # regenerated: the old request no longer matters
    client.post(f"/api/action-plans/{second['action_plan_id']}/request-review")
    as_doctor(monkeypatch)
    assert [entry["action_plan_id"] for entry in client.get(BASE).json()["plans"]] == [second["action_plan_id"]]


# ---------- Doctor edits ----------


def test_doctor_edit_locks_the_item_clears_citations_and_logs_feedback(client, patient, assigned, monkeypatch):
    plan = generate(client)
    item = next(entry for entry in plan["items"] if entry["guideline_sources"])
    as_doctor(monkeypatch)
    response = client.patch(
        f"{BASE}/{plan['action_plan_id']}/items/{item['action_item_id']}",
        json={"next_step": "Take your amlodipine at the same time each morning, then log a BP reading.",
              "goal": {"target": "Morning BP reading", "sessions_per_week": 5, "suggested_days": ["monday"]},
              "reason_codes": ["too_generic"], "comment": "Tie it to the morning tablet."},
    )
    assert response.status_code == 200, response.text
    edited = next(entry for entry in response.json()["action_plan"]["items"] if entry["action_item_id"] == item["action_item_id"])
    assert edited["source"] == "doctor" and edited["locked"] is True
    assert edited["guideline_sources"] == [] and "amlodipine" in edited["next_step"]  # a doctor may name a medicine
    assert edited["goal"]["target"] == "Morning BP reading" and edited["goal"]["sessions_per_week"] == 5
    assert len(edited["goal"]["suggested_days"]) == 5
    [row] = feedback(plan["action_plan_id"])
    assert row["verdict"] == "edited" and row["reason_codes"] == ["too_generic"] and row["comment"] == "Tie it to the morning tablet."
    assert row["before_json"]["next_step"] == item["next_step"] and row["before_json"]["guideline_sources"]
    assert row["after_json"]["next_step"].startswith("Take your amlodipine") and row["after_json"]["guideline_sources"] == []


def test_doctor_text_skips_the_ai_only_checks(client, patient, assigned, monkeypatch):
    """The AI checks (figures, heart-rate targets, wording, salt substitutes, medicines) don't apply to a doctor."""
    plan = generate(client)
    item = plan["items"][0]
    as_doctor(monkeypatch)
    url = f"{BASE}/{plan['action_plan_id']}/items/{item['action_item_id']}"
    for change in (
        {"reason": "Because you have hypertension, this matters."},
        {"next_step": "Switch to a salt substitute at home (G1)."},
        {"next_step": "Keep your heart rate under 110 bpm on walks."},
        {"measure": "Aim for an LDL of 2.6 mmol/L at the next check."},
        {"next_step": "Take amlodipine 5 mg every morning."},
    ):
        response = client.patch(url, json={**change, "reason_codes": ["too_generic"]})
        assert response.status_code == 200, (change, response.text)
    assert len(feedback(plan["action_plan_id"])) == 5


def test_doctor_text_still_needs_text_and_known_values(client, patient, assigned, monkeypatch):
    plan = generate(client)
    item = plan["items"][0]
    as_doctor(monkeypatch)
    url = f"{BASE}/{plan['action_plan_id']}/items/{item['action_item_id']}"
    blank = client.patch(url, json={"title": "   ", "reason_codes": ["wrong_number"]})
    assert blank.status_code == 422 and blank.json()["detail"]["issues"] == ["the title is empty"]
    assert client.patch(url, json={"reason_codes": ["vibes"]}).status_code == 422
    assert client.patch(url, json={"pillar": "sleep"}).status_code == 422
    assert client.patch(url, json={"factor_key": "astrology"}).status_code == 422
    assert feedback(plan["action_plan_id"]) == []  # nothing saved for rejected edits


def test_doctor_cannot_add_exercise_while_bp_is_very_high(client, patient, assigned, monkeypatch):
    patient(assessment_input=VERY_HIGH_BP)
    plan = generate(client)
    as_doctor(monkeypatch)
    url = f"{BASE}/{plan['action_plan_id']}/items"
    exercise = client.post(url, json={"title": "Gentle stretches", "next_step": "Five minutes after waking.", "pillar": "exercise"})
    assert exercise.status_code == 422 and exercise.json()["detail"]["issues"][0].startswith("exercise_not_allowed")
    walking = client.post(url, json={"title": "Fresh air", "next_step": "Go walking after dinner.", "pillar": "habits"})
    assert walking.status_code == 422
    habit = client.post(url, json={"title": "Check your BP twice a day", "next_step": "Morning and evening, seated.", "pillar": "habits"})
    assert habit.status_code == 201, habit.text


def test_doctor_add_and_remove(client, patient, assigned, monkeypatch):
    plan = generate(client)
    as_doctor(monkeypatch)
    added = client.post(
        f"{BASE}/{plan['action_plan_id']}/items",
        json={"title": "Bring your tablets to the next visit", "next_step": "Put all your medicines in one bag this week.",
              "pillar": "habits", "reason_codes": ["doesnt_fit"]},
    )
    assert added.status_code == 201, added.text
    items = added.json()["action_plan"]["items"]
    new = next(entry for entry in items if entry["title"] == "Bring your tablets to the next visit")
    assert new["source"] == "doctor" and new["locked"] is True and new["pillar"] == "habits"
    assert new["goal"]["target"] == "Bring your tablets to the next visit"
    removable = next(entry for entry in items if entry["source"] != "doctor")
    removed = client.delete(
        f"{BASE}/{plan['action_plan_id']}/items/{removable['action_item_id']}?reason_codes=wrong_factor&reason_codes=unsafe&comment=Not%20for%20her"
    )
    assert removed.status_code == 200
    assert removable["action_item_id"] not in [entry["action_item_id"] for entry in removed.json()["action_plan"]["items"]]
    rows = feedback(plan["action_plan_id"])
    assert [(row["verdict"], row["reason_codes"]) for row in rows] == [("added", ["doesnt_fit"]), ("removed", ["wrong_factor", "unsafe"])]
    assert rows[0]["before_json"] is None and rows[0]["after_json"]["title"] == "Bring your tablets to the next visit"
    assert rows[1]["before_json"]["title"] == removable["title"] and rows[1]["after_json"] is None and rows[1]["comment"] == "Not for her"


# ---------- Review ----------


def test_review_saves_a_snapshot_and_patient_changes_keep_it(client, patient, assigned, monkeypatch):
    plan = generate(client)
    plan_id = plan["action_plan_id"]
    as_doctor(monkeypatch)
    reviewed = client.post(f"{BASE}/{plan_id}/review", json={"status": "reviewed", "note_to_patient": "Good plan, start with the walks."})
    assert reviewed.status_code == 200, reviewed.text
    review = reviewed.json()["latest_review"]
    assert review["status"] == "reviewed" and len(review["reviewed_items_snapshot"]) == len(plan["items"])
    assert {row["verdict"] for row in feedback(plan_id)} == {"ok"} and len(feedback(plan_id)) == len(plan["items"])

    as_patient(monkeypatch)
    seen = client.get("/api/action-plans/assessment/a-1").json()["action_plan"]["review"]
    assert seen["status"] == "reviewed" and seen["reviewed_by"] == "Dr Aminah"
    assert seen["note_to_patient"] == "Good plan, start with the walks." and seen["reviewed_at"]
    assert seen["modified_since_review"] is False

    pillars = [item["pillar"] for item in plan["items"]]
    removable = next(item for item in plan["items"] if pillars.count(item["pillar"]) > 1)
    assert client.delete(f"/api/action-plans/{plan_id}/items/{removable['action_item_id']}").status_code == 200
    after = client.get("/api/action-plans/assessment/a-1").json()["action_plan"]["review"]
    assert after["status"] == "reviewed" and after["modified_since_review"] is True
    assert len(storage.latest_plan_review(plan_id)["reviewed_items_snapshot"]) == len(plan["items"])  # unchanged

    as_doctor(monkeypatch)
    client.post(f"{BASE}/{plan_id}/review", json={"status": "reviewed_with_changes"})
    assert storage.get_action_plan_by_id(plan_id)["modified_since_review"] is False
    # A re-review logs no second "ok" for items already approved.
    assert len(feedback(plan_id)) == len(plan["items"])


def test_book_visit_review_approves_no_items(client, patient, assigned, monkeypatch):
    plan = generate(client)
    plan_id = plan["action_plan_id"]
    as_doctor(monkeypatch)
    response = client.post(f"{BASE}/{plan_id}/review", json={"status": "please_book_visit", "note_to_patient": "Please come in."})
    assert response.status_code == 200 and response.json()["latest_review"]["status"] == "please_book_visit"
    assert feedback(plan_id) == []

    # Edited items keep their single "edited" row; only the untouched ones become "ok" on a later approval.
    item = plan["items"][0]
    client.patch(f"{BASE}/{plan_id}/items/{item['action_item_id']}", json={"title": "Check BP at home", "reason_codes": ["too_generic"]})
    client.post(f"{BASE}/{plan_id}/review", json={"status": "reviewed_with_changes"})
    client.post(f"{BASE}/{plan_id}/review", json={"status": "reviewed_with_changes"})
    rows = feedback(plan_id)
    assert [row["verdict"] for row in rows].count("edited") == 1
    assert [row["verdict"] for row in rows].count("ok") == len(plan["items"]) - 1


@pytest.mark.legacy_only
def test_patient_swap_after_review_marks_the_plan_changed(client, patient, assigned, monkeypatch):
    plan = generate(client)
    as_doctor(monkeypatch)
    client.post(f"{BASE}/{plan['action_plan_id']}/review", json={"status": "reviewed"})
    as_patient(monkeypatch)
    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    target = next(item for item in plan["items"] if item["factor_key"] == "smoking")
    alternative = ActionPlanItemPayload(
        title="Chew sugar-free gum when a craving starts", priority="high", factor="Smoking", difficulty="easy", reason="Cravings pass.",
        timeframe="This week", specific_examples=["After meals"], next_step="Keep gum in your bag this week.",
        barrier_plan="On busy days, keep it short.", measure="Cravings beaten", factor_key="smoking", pillar="habits",
        **template_goal("smoking", "habits"),  # the template's goal, so the number check (flag on) accepts it
    )
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_alternative_item", lambda *args, **kwargs: (alternative, set()))
    swapped = client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{target['action_item_id']}/swap")
    assert swapped.status_code == 200, swapped.text
    assert swapped.json()["action_plan"]["review"]["modified_since_review"] is True


# ---------- Locked items ----------


def test_patient_cannot_swap_or_remove_a_doctor_item(client, patient, assigned, monkeypatch):
    plan = generate(client)
    item = plan["items"][0]
    as_doctor(monkeypatch)
    client.patch(f"{BASE}/{plan['action_plan_id']}/items/{item['action_item_id']}", json={"title": "Quit date: 1 January"})
    as_patient(monkeypatch)
    url = f"/api/action-plans/{plan['action_plan_id']}/items/{item['action_item_id']}"
    removed = client.delete(url)
    assert removed.status_code == 403 and "doctor" in removed.json()["detail"]
    assert client.post(f"{url}/swap").status_code == 403


def test_regenerating_keeps_doctor_items_even_when_starting_small(client, patient, assigned, monkeypatch):
    plan = generate(client)
    as_doctor(monkeypatch)
    for title, pillar in (("Walk with your daughter on Sundays", "exercise"), ("Bring your BP diary to clinic", "habits")):
        client.post(f"{BASE}/{plan['action_plan_id']}/items", json={"title": title, "next_step": "Do it this week.", "pillar": pillar})
    client.post(f"{BASE}/{plan['action_plan_id']}/review", json={"status": "reviewed_with_changes"})

    as_patient(monkeypatch)
    again = generate(client, {**PREFS, "readiness": "start_small"})
    assert again["action_plan_id"] != plan["action_plan_id"]
    doctor_items = [item for item in again["items"] if item["source"] == "doctor"]
    assert sorted(item["title"] for item in doctor_items) == ["Bring your BP diary to clinic", "Walk with your daughter on Sundays"]
    assert all(item["locked"] for item in doctor_items)
    assert {item["pillar"] for item in again["items"]} == {"exercise", "diet", "habits"}
    assert again["review"]["status"] == "not_reviewed" and again["review"]["modified_since_review"] is False
    if v2_enabled():
        # V2: the doctor's items are kept on top of the start-small cap and never push out a required habit.
        machine = [item for item in again["items"] if not item["locked"]]
        assert len(machine) <= 3 and {"blood_pressure", "smoking"} <= {item["factor_key"] for item in machine}
    else:
        # Start small: one per pillar, but the doctor's items take their pillars' places rather than being dropped.
        assert len(again["items"]) == 3


def test_a_doctor_added_medicine_card_is_kept_on_regeneration(client, patient, assigned, monkeypatch):
    # Generated plans never create a medicine card; one the doctor adds by hand is locked and carried over.
    plan = generate(client)
    as_doctor(monkeypatch)
    client.post(f"{BASE}/{plan['action_plan_id']}/items",
                json={"title": "Take your evening tablet with dinner", "next_step": "Set a phone reminder for dinner time.",
                      "pillar": "habits", "factor_key": "medicine_adherence"})
    as_patient(monkeypatch)
    again = generate(client, {**PREFS, "takes_prescribed_medicine": True})
    medicine = [item for item in again["items"] if item["factor_key"] == "medicine_adherence"]
    assert [(item["title"], item["source"], item["locked"]) for item in medicine] == [
        ("Take your evening tablet with dinner", "doctor", True)
    ]


def test_acute_bp_still_drops_a_doctor_exercise_item(client, patient, assigned, monkeypatch):
    plan = generate(client)
    as_doctor(monkeypatch)
    client.post(f"{BASE}/{plan['action_plan_id']}/items", json={"title": "Swim twice a week", "next_step": "Book a lane.", "pillar": "exercise"})
    as_patient(monkeypatch)
    patient(assessment_input=VERY_HIGH_BP)
    again = generate(client)
    assert not any(item["pillar"] == "exercise" for item in again["items"])
    assert again["items"][0]["factor_key"] == "bp_urgent"


# ---------- Ask my doctor to review ----------


def test_request_review_goes_to_the_chosen_doctor_and_is_idempotent(client, patient, doctors, monkeypatch):
    plan = generate(client)
    url = f"/api/action-plans/{plan['action_plan_id']}/request-review"
    assert appointments.assigned_doctor_id(USER) is None
    # The choice is permanent, so it is never made for the patient, and only a doctor taking new patients will do.
    unchosen = client.post(url)
    assert unchosen.status_code == 409 and "Choose a clinician" in unchosen.json()["detail"]
    assert client.post(url, json={"doctor_id": OTHER_DOCTOR}).status_code == 409
    assert appointments.assigned_doctor_id(USER) is None
    first = client.post(url, json={"doctor_id": DOCTOR})
    assert first.status_code == 200
    requested = first.json()["action_plan"]["review"]["requested_at"]
    assert requested and first.json()["action_plan"]["review"]["flags"] == ["patient_request"]
    assert appointments.assigned_doctor_id(USER) == DOCTOR
    assert client.post(url).json()["action_plan"]["review"]["requested_at"] == requested

    as_doctor(monkeypatch)
    assert [entry["action_plan_id"] for entry in client.get(BASE).json()["plans"]] == [plan["action_plan_id"]]
    client.post(f"{BASE}/{plan['action_plan_id']}/review", json={"status": "reviewed"})
    as_patient(monkeypatch)
    unchanged = client.post(url).json()["action_plan"]["review"]
    assert unchanged["status"] == "reviewed"  # nothing new to review

    pillars = [item["pillar"] for item in plan["items"]]
    removable = next(item for item in plan["items"] if pillars.count(item["pillar"]) > 1)
    client.delete(f"/api/action-plans/{plan['action_plan_id']}/items/{removable['action_item_id']}")
    requeued = client.post(url).json()["action_plan"]["review"]
    assert requeued["status"] == "not_reviewed" and requeued["modified_since_review"] is True


def test_request_review_without_any_doctor(client, patient):
    plan = generate(client)
    response = client.post(f"/api/action-plans/{plan['action_plan_id']}/request-review")
    assert response.status_code == 409


def test_another_patient_cannot_request_review(client, patient, doctors, monkeypatch):
    plan = generate(client)
    sign_in(monkeypatch, "00000000-0000-0000-0000-00000000ffff")
    assert client.post(f"/api/action-plans/{plan['action_plan_id']}/request-review").status_code == 404


# ---------- Standing instructions ----------


def test_clearance_keeps_only_the_safety_answers_the_doctor_ticked(client, patient, assigned, monkeypatch):
    yes = {**PREFS, "screening": {**NO, "heart_disease_or_stroke": True}}
    generate(client, yes)
    as_doctor(monkeypatch)
    url = f"/api/clinician/patients/{USER}/care-directives"
    saved = client.put(url, json={"exercise_clearance": "moderate", "max_minutes": 20, "acknowledged_safety_flags": []})
    assert saved.status_code == 200, saved.text
    assert saved.json()["care_directive"]["acknowledged_safety_flags"] == []  # not filled in from the answers
    assert client.get(url).json()["care_directive"]["max_minutes"] == 20
    assert client.put(url, json={"clinical_diet_tags": ["keto"]}).status_code == 422
    assert client.put(url, json={"acknowledged_safety_flags": ["sore_toe"]}).status_code == 422

    as_patient(monkeypatch)
    unticked = generate(client, yes)
    assert unticked["constraints"]["exercise"]["restricted"] is True and unticked["review"]["clearance_suspended"] is True

    as_doctor(monkeypatch)
    client.put(url, json={"exercise_clearance": "moderate", "max_minutes": 20, "acknowledged_safety_flags": ["heart_disease_or_stroke"]})
    as_patient(monkeypatch)
    ticked = generate(client, yes)
    assert ticked["constraints"]["exercise"]["restricted"] is False and ticked["review"]["clearance_suspended"] is False


def test_no_exercise_from_the_doctor_says_so(client, patient, assigned):
    """Below 180/110 a "none" clearance is the doctor's instruction, which the patient's no-exercise note names."""
    save_directive(DOCTOR, USER, CareDirective(exercise_clearance="none", max_minutes=15, max_sessions=3))
    plan = generate(client)
    exercise = plan["constraints"]["exercise"]
    assert exercise["allowed"] is False and exercise["restricted_reason"] == "doctor_instruction"
    doctor = plan["constraints"]["doctor"]
    assert doctor["why"][0] == rules()["directives"]["clearance_descriptions"]["none"]
    assert "Your doctor set an exercise limit of up to 15 minutes a session and 3 days a week." in doctor["why"]
    assert set(doctor["why"]) <= set(plan["constraints"]["why"])

    patient(assessment_input=VERY_HIGH_BP)
    acute = generate(client)
    assert acute["constraints"]["exercise"]["restricted_reason"] == "very_high_blood_pressure"


def test_doctor_only_fields_stay_out_of_the_ai_context():
    limits = build_constraints(make_assessment(), DEFAULT_INPUT, ["blood_pressure"], PREFS, CareDirective(max_minutes=15, doctor_note="x"))
    from app.services.action_plan_constraints import PROMPT_EXCLUDE

    dumped = limits.model_dump(exclude=PROMPT_EXCLUDE)
    assert "why" not in dumped and not {"why", "max_minutes", "max_sessions"} & set(dumped["doctor"])
