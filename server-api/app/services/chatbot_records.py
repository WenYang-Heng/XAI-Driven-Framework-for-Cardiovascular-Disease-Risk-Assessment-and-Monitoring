"""The signed-in patient's own saved records, for the chatbot (stage 8, commit 6). Read only.

Each part is loaded through the service its page uses, for the account that is signed in, and only when a question needs it.
Nothing here comes from the request. A failed read raises `Unavailable`, so an outage is never reported as an empty record.
"""

import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cached_property
from typing import Any

from app.features import TEHRAN_MODEL
from app.services import action_plan_directives, action_plan_service, appointments, patient_model, score_card, storage
from app.services.action_plan_constraints import build_constraints
from app.services.action_plan_factors import bp_follow_up, bp_reading, same_encounter_bp
from app.services.action_plan_quality import blocked_food_pattern
from app.services.chatbot_numbers import patient_now
from app.services.lab_units import in_mmol


class Unavailable(Exception):
    """A record could not be read. `what` names it in patient words."""

    def __init__(self, what: str):
        super().__init__(what)
        self.what = what


def _read(what: str, load: Callable[[], Any]) -> Any:
    try:
        return load()
    except Exception as error:
        print(f"[chatbot] record_unavailable what={what!r} reason={type(error).__name__}", file=sys.stderr, flush=True)
        raise Unavailable(what) from error


@dataclass(frozen=True)
class Limits:
    """What the chat may advise this patient, from the same rules as the action plan (action_plan_constraints)."""

    exercise: str = "open"  # open | light | off
    reason: str | None = None  # why it is limited: very_high_blood_pressure | warning_sign | screening_answer | doctor_instruction | high_estimated_risk | not_checked
    urgent: bool = False  # the highest blood pressure band: medical review before any lifestyle advice
    reading: str | None = None
    checked_on: Any = None  # when that reading was saved
    follow_up: str | None = None
    foods_to_avoid: tuple[str, ...] = ()
    blocked_food: re.Pattern[str] | None = None


@dataclass
class Records:
    """One patient's records for one chat message; each part is read at most once."""

    user_id: str

    @cached_property
    def check_ins(self) -> list[dict[str, Any]]:
        """Newest first."""
        return _read("results", lambda: storage.patient_assessment_history(self.user_id))

    @property
    def latest(self) -> dict[str, Any] | None:
        return self.check_ins[0] if self.check_ins else None

    @cached_property
    def plan(self) -> dict[str, Any] | None:
        """The saved plan for the latest check-in, as the Action Plan page shows it."""
        latest = self.latest
        if latest is None:
            return None
        return _read("action plan", lambda: action_plan_service.get_action_plan_for_assessment(str(latest["assessment_id"]), self.user_id))

    @cached_property
    def has_older_plan(self) -> bool:
        return _read("action plan", lambda: storage.latest_action_plan_for_user(self.user_id)) is not None

    @cached_property
    def reminders(self) -> list[dict[str, Any]]:
        return _read("reminders", lambda: storage.list_reminders(self.user_id))

    @cached_property
    def upcoming_appointments(self) -> list[dict[str, Any]]:
        """Scheduled and not over, soonest first; cancelled and rescheduled ones are left out by the service."""
        return _read("appointments", lambda: appointments.list_my_appointments(self.user_id, "upcoming"))

    @cached_property
    def doctor(self) -> str | None:
        """The assigned doctor's name, or None when there is no doctor yet."""
        def load() -> str | None:
            doctor_id = appointments.assigned_doctor_id(self.user_id)
            return appointments.doctor_display_name(doctor_id) if doctor_id else None

        return _read("doctor", load)

    def doctor_name(self, doctor_id: str) -> str:
        return _read("doctor", lambda: appointments.doctor_display_name(doctor_id))

    @cached_property
    def limits(self) -> Limits:
        """Exercise and food limits from the latest reading, the plan's safety answers and the doctor's instructions. If they
        can't be read, exercise counts as off: a missing check must not look like a clear one."""
        try:
            latest = self.latest or {}
            directive, _ = _read("doctor's instructions", lambda: action_plan_directives.load_directive(self.user_id))
            saved_plan = self.plan or _read("action plan", lambda: storage.latest_action_plan_for_user(self.user_id))
            metadata = (saved_plan or {}).get("generation_metadata")
            preferences = metadata.get("preferences") if isinstance(metadata, dict) else None
        except Unavailable:
            return Limits(exercise="off", reason="not_checked")
        constraints = build_constraints(latest, latest, [], preferences, directive)
        exercise = constraints.exercise
        timing = getattr(directive, "follow_up_timing", None)
        reading_inputs = {**latest, "_doctor_follow_up_timing": timing} if timing else latest
        return Limits(
            exercise="off" if not exercise.allowed else "light" if exercise.restricted else "open",
            reason=exercise.restricted_reason,
            urgent=same_encounter_bp(latest),
            reading=bp_reading(latest),
            checked_on=moment_of(latest),
            follow_up=bp_follow_up(reading_inputs) if exercise.restricted_reason == "very_high_blood_pressure" else None,
            foods_to_avoid=tuple(constraints.diet.clinical_forbidden_terms),
            blocked_food=blocked_food_pattern(constraints),
        )


def moment_of(check_in: dict[str, Any]) -> Any:
    return check_in.get("assessed_at") or check_in.get("created_at")


def is_current_score(check_in: dict[str, Any]) -> bool:
    """Scored by the model patients use now, so it can be explained, compared and tried changes on."""
    if patient_model.uses_tehran():
        return check_in.get("prediction_method") == TEHRAN_MODEL
    return score_card.card_version_of(check_in) == score_card.CARD_VERSION


def tehran_of(check_in: dict[str, Any]) -> dict[str, Any] | None:
    """What the Tehran model explained about this check-in (patient_risk.py), or None for another method."""
    explanation = check_in.get("explanation")
    model = explanation.get("risk_model") if isinstance(explanation, dict) else None
    return model if isinstance(model, dict) and check_in.get("prediction_method") == TEHRAN_MODEL else None


def is_comparable(latest: dict[str, Any], earlier: dict[str, Any]) -> bool:
    """Both have an estimate made by the same version of the same model."""
    if None in (latest.get("risk_score"), earlier.get("risk_score")) or not is_current_score(earlier):
        return False
    versions = [(tehran_of(item) or {}).get("model_version") for item in (latest, earlier)]
    return versions[0] == versions[1]


def factors_of(check_in: dict[str, Any]) -> list[dict[str, Any]]:
    """The factors that raise this estimate, biggest first. For the Tehran model: above that of a typical person of the same age and
    sex. HDL is not marked as something they can change, because no simple change sets it."""
    if model := tehran_of(check_in):
        return [
            {**item, "changeable": item.get("key") != "hdl", "risk_if_changed": None, "change_hint": None}
            for item in sorted(model.get("factors") or [], key=lambda item: -(item.get("weight") or 0)) if item.get("applies")
        ]
    explanation = check_in.get("explanation")
    card = explanation.get("score_card") if isinstance(explanation, dict) else None
    factors = card.get("factors") if isinstance(card, dict) else None
    return sorted((in_mmol(item) for item in factors or [] if item.get("applies")), key=lambda item: -(item.get("weight") or 0))


def reminder_moments_today(reminder: dict[str, Any], now: datetime | None = None) -> datetime | None:
    """When a scheduled reminder is due on the patient's current day (its first time today), or None."""
    now = now or patient_now()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    due = next_time(reminder, start - timedelta(seconds=1))
    return due if due and due < start + timedelta(days=1) else None


def next_time(reminder: dict[str, Any], after: datetime | None = None) -> datetime | None:
    """The first time a reminder is due after `after` (now by default), on the patient's clock. None when a one-time reminder is past."""
    after = after or patient_now()
    first = storage._parse_datetime(reminder["reminder_time"])
    if first <= after:
        following = storage._next_reminder_time(reminder, now=after)
        if following is None:
            return None
        first = storage._parse_datetime(following)
    return first.astimezone(after.tzinfo)
