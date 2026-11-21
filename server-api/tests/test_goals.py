"""One goal per action (no weekly schedule)."""

from app.services.action_plan_constraints import build_constraints
from app.services.action_plan_goals import saved_goal, session_minutes, spread_days, tidy_goal
from tests.conftest import make_assessment


def goal(target="10-minute walk", sessions=3, days=("monday", "wednesday", "friday")):
    return {"target": target, "sessions_per_week": sessions, "suggested_days": list(days)}


def test_spread_days_keeps_preferred_and_spreads_extras():
    assert spread_days(3, ["monday", "friday"]) == ["monday", "wednesday", "friday"]
    assert spread_days(2, ["monday", "wednesday", "friday"]) == ["monday", "wednesday"]
    assert spread_days(0, ["monday"]) == []


def test_tidy_goal_clamps_sessions_and_matches_days():
    tidy = tidy_goal(" walk ", 6, ["friday", "monday", "monday"], session_cap=3)
    assert tidy == {"target": "walk", "sessions_per_week": 3, "suggested_days": ["monday", "wednesday", "friday"]}
    assert tidy_goal("Book a check-up", 1, [])["suggested_days"] == []  # one-off


def test_saved_goal_reads_current_and_older_plans():
    assert saved_goal({"goal": goal()}) == goal()
    weekly = {"weeks": [{"week": 1, "step": "a", "target": "walk", "sessions_per_week": 3, "suggested_days": []},
                        {"week": 2, "step": "b", "target": "walk", "sessions_per_week": 4, "suggested_days": []}],
              "current_week": 2, "sessions_adjust": -1}
    assert saved_goal(weekly)["sessions_per_week"] == 3
    assert saved_goal({"factor_key": "general"}) is None


def test_session_minutes_ignores_weekly_totals():
    assert session_minutes("15-20 minute walk") == 20
    assert session_minutes("Build up to 150 minutes a week") is None


def test_constraints_have_no_plan_length():
    constraints = build_constraints(make_assessment(), {"systolic_bp": 130, "diastolic_bp": 80}, [],
                                    {"time_per_day": "15-20", "readiness": "somewhat_ready", "main_barriers": ["busy"], "diets": []})
    assert "plan_weeks" not in constraints.model_dump()
