from app.services.food_swaps import all_swaps, diet_focus, select_food_swaps, swap_examples


def by_instead_of() -> dict[str, dict]:
    return {swap["instead_of"]: swap for swap in all_swaps()}


def test_swap_file_is_well_formed():
    swaps = all_swaps()
    assert 30 <= len(swaps) <= 50
    allowed_tags = {"halal", "vegetarian", "high_sodium", "high_sat_fat", "high_sugar", "portion"}
    for swap in swaps:
        assert swap["instead_of"] and swap["try"] and swap["why_tag"]
        assert set(swap["tags"]) <= allowed_tags
        assert swap["pillar"] == "diet"
        assert swap["reviewed"] is False  # drafted content, pending human review


def test_focus_comes_from_flagged_factors():
    assert diet_focus(["blood_pressure"]) == ["high_sodium"]
    assert diet_focus(["glucose", "cholesterol"]) == ["high_sugar", "high_sat_fat"]
    assert diet_focus(["smoking"]) == ["high_sodium", "high_sugar", "portion"]  # general healthy eating


def test_diets_are_strict_filters():
    lookup = by_instead_of()
    for diets in (["halal"], ["vegetarian"], ["halal", "vegetarian"]):
        for swap in select_food_swaps(["blood_pressure", "cholesterol", "glucose"], diets, limit=50):
            assert set(diets) <= set(lookup[swap["instead_of"]]["tags"])


def test_blood_pressure_ranks_salt_swaps_first_and_is_deterministic():
    first = select_food_swaps(["blood_pressure"], [], limit=6)
    assert first == select_food_swaps(["blood_pressure"], [], limit=6)
    lookup = by_instead_of()
    assert all("high_sodium" in lookup[swap["instead_of"]]["tags"] for swap in first)


def test_examples_are_short_card_text():
    examples = swap_examples(["glucose"], ["halal"], limit=4)
    assert len(examples) == 4
    assert all(" instead of " in example for example in examples)
