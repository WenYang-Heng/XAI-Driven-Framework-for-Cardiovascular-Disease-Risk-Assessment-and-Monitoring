"""The what-if reply guard used by scripts/eval_what_if.py flags relative and ungrounded numbers."""

from scripts.eval_what_if import CASES, guard_reply

CARD = {
    "baseline_label": "57%", "scenario_label": "43%", "best_label": "9%",
    "change_text": "14 percentage points lower", "natural_frequency": "About 43 out of 100 people",
    "changes": [{"change_text": "9 percentage points lower"}],
}


def test_a_grounded_reply_passes():
    reply = "With these changes your estimate would be about 43%, compared with 57% now (14 percentage points lower). About 43 out of 100 people with these values."
    assert guard_reply(reply, CARD) == []


def test_relative_percentages_are_flagged():
    for reply in ["Quitting gives a 40% lower risk.", "This would reduce your risk by 25%.", "Losing weight halves your risk.", "Your risk is 2 times lower."]:
        assert any(problem.startswith("relative") for problem in guard_reply(reply, CARD)), reply


def test_numbers_not_on_the_card_are_flagged():
    problems = guard_reply("Your risk drops to 30%, 27 percentage points lower; about 30 out of 100 people.", CARD)
    assert {p.split(":")[0] for p in problems} == {"ungrounded percent", "ungrounded points", "ungrounded frequency"}


def test_the_eval_set_is_big_enough():
    assert len(CASES) >= 40
