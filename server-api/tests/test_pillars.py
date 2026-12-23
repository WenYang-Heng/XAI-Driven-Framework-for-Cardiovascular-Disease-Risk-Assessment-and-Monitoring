from app.services.action_plan_pillars import PILLARS, allowed_pillars, compose_plan, default_pillar, resolve_pillar


def item(title: str, factor_key: str, pillar: str | None = None) -> dict:
    return {"title": title, "factor_key": factor_key, "pillar": pillar}


def prevention(pillar: str) -> dict:
    return item(f"Prevention {pillar}", "general", pillar)


RANK = {"high_risk": 0, "smoking": 1, "weight": 2, "blood_pressure": 3}


def test_factor_pillar_map():
    assert allowed_pillars("weight") == ("exercise", "diet")
    assert allowed_pillars("blood_pressure") == ("diet", "habits")
    assert allowed_pillars("smoking") == ("habits",)
    assert allowed_pillars("general") == PILLARS
    assert allowed_pillars("unknown_factor") == PILLARS


def test_default_and_resolve_pillar():
    assert default_pillar("activity") == "exercise"
    assert default_pillar("cholesterol") == "diet"
    assert default_pillar("general") == "habits"  # legacy items with no factor default to habits
    assert resolve_pillar("blood_pressure", "habits") == "habits"
    assert resolve_pillar("smoking", "diet") == "habits"  # invalid pillar for the factor is corrected
    assert resolve_pillar("weight", None) == "exercise"


def test_every_pillar_is_covered_with_top_ups():
    items = [item("Quit", "smoking", "habits"), item("Less salt", "blood_pressure", "diet")]
    plan = compose_plan(items, RANK, start_small=False, top_up=prevention)
    assert {entry["pillar"] for entry in plan} == set(PILLARS)
    assert any(entry["title"] == "Prevention exercise" for entry in plan)


def test_start_small_is_exactly_one_per_pillar_and_keeps_the_most_important():
    items = [
        item("BP log", "blood_pressure", "habits"),
        item("Quit", "smoking", "habits"),
        item("Walk", "weight", "exercise"),
        item("Plate", "weight", "diet"),
        item("Less salt", "blood_pressure", "diet"),
    ]
    plan = compose_plan(items, RANK, start_small=True, top_up=prevention)
    assert [entry["title"] for entry in plan] == ["Quit", "Walk", "Plate"]


def test_max_six_items_with_pillar_coverage_first():
    items = [item(f"Habit {index}", "smoking", "habits") for index in range(8)] + [item("Walk", "weight", "exercise")]
    plan = compose_plan(items, RANK, start_small=False, top_up=prevention)
    assert len(plan) == 6
    assert {entry["pillar"] for entry in plan} == set(PILLARS)


def test_order_follows_factor_rank_and_duplicates_are_dropped():
    items = [
        item("Less salt", "blood_pressure", "diet"),
        item("Check-up", "high_risk", "habits"),
        item("check-up", "high_risk", "habits"),  # same title, different case
        item("Walk", "weight", "exercise"),
    ]
    plan = compose_plan(items, RANK, start_small=False, top_up=prevention)
    assert [entry["title"] for entry in plan] == ["Check-up", "Walk", "Less salt"]
