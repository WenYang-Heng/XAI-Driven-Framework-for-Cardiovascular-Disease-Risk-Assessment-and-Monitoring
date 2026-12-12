"""A patient's standing instructions from their doctor (public.patient_care_directives).

The doctor is the one in public.doctor_patient_assignments (migration 017, shared with appointments). Every new
action plan follows the instructions (action_plan_constraints.build_constraints applies them), except where an
acute safety rule wins. See docs/action-plan-clinician-review.md.
"""

import sys
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.services import appointments, storage

ExerciseClearance = Literal["moderate", "light", "none"]
SAFETY_TOPICS = ("high_risk", "bp_urgent", "activity_safety", "medicine_adherence")


def _rules() -> dict[str, Any]:
    from app.services.action_plan_constraints import rules  # late import: constraints imports this module

    return rules()


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value.strip() for value in values if value and value.strip()))


class CareDirective(BaseModel):
    """What a doctor may set for one patient. Unknown keys are rejected so a typo never silently does nothing."""

    exercise_clearance: ExerciseClearance | None = None
    acknowledged_safety_flags: list[str] = Field(default_factory=list)
    max_minutes: int | None = Field(None, ge=5, le=60)
    max_sessions: int | None = Field(None, ge=1, le=7)
    clinical_diet_tags: list[str] = Field(default_factory=list)
    foods_to_avoid: list[str] = Field(default_factory=list, max_length=20)
    diet_focus: list[str] = Field(default_factory=list, max_length=5)
    topics_include: list[str] = Field(default_factory=list)
    topics_exclude: list[str] = Field(default_factory=list)
    follow_up_timing: str | None = None
    doctor_note: str | None = Field(None, max_length=1000)

    @field_validator("acknowledged_safety_flags")
    @classmethod
    def known_flags(cls, values: list[str]) -> list[str]:
        known = _rules()["exercise"]["screening"]["questions"]
        unknown = [value for value in values if value not in known]
        if unknown:
            raise ValueError(f"unknown safety question(s): {', '.join(unknown)}")
        return _unique(values)

    @field_validator("clinical_diet_tags")
    @classmethod
    def known_tags(cls, values: list[str]) -> list[str]:
        known = [key for key, value in _rules()["clinical_diet_tags"].items() if isinstance(value, dict)]
        unknown = [value for value in values if value not in known]
        if unknown:
            raise ValueError(f"unknown diet tag(s): {', '.join(unknown)}")
        return _unique(values)

    @field_validator("topics_include", "topics_exclude")
    @classmethod
    def known_topics(cls, values: list[str]) -> list[str]:
        known = _rules()["directives"]["topic_keys"]
        unknown = [value for value in values if value not in known]
        if unknown:
            raise ValueError(f"not a topic a doctor can include or leave out: {', '.join(unknown)}")
        return _unique(values)

    @field_validator("foods_to_avoid", "diet_focus")
    @classmethod
    def short_words(cls, values: list[str]) -> list[str]:
        cleaned = _unique(values)
        if any(len(value) > 60 for value in cleaned):
            raise ValueError("each entry must be at most 60 characters")
        return cleaned

    @field_validator("follow_up_timing")
    @classmethod
    def known_timing(cls, value: str | None) -> str | None:
        if value is not None and value not in _rules()["directives"]["follow_up_timings"]:
            raise ValueError("follow_up_timing must be one of the timings in the rules file")
        return value

    @field_validator("doctor_note")
    @classmethod
    def blank_note_is_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


def load_directive(patient_id: str) -> tuple[CareDirective | None, dict[str, Any] | None]:
    """The patient's standing instructions (validated) and the stored row (for the plan's audit snapshot)."""
    row = storage.get_care_directive(patient_id)
    if not row:
        return None, None
    fields = {key: value for key in CareDirective.model_fields if (value := row.get(key)) is not None}
    try:
        return CareDirective(**fields), row
    except ValidationError as error:
        # Saved before a rules-file change (e.g. a diet tag renamed): keep it; build_constraints skips unknown values.
        print(f"[action-plan] directive_outdated fields={[e['loc'][0] for e in error.errors()]}", file=sys.stderr, flush=True)
        return CareDirective.model_construct(**fields), row


def snapshot(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """What is copied into a plan's generation_metadata: the instructions as they were when the plan was made."""
    if not row:
        return None
    keys = ("doctor_id", "updated_at", *CareDirective.model_fields)
    return {key: row.get(key) for key in keys}


def ensure_assigned_doctor(doctor_id: str, patient_id: str) -> None:
    """403 unless `doctor_id` is the patient's assigned doctor (doctor_patient_assignments)."""
    if not doctor_id or appointments.assigned_doctor_id(patient_id) != doctor_id:
        raise HTTPException(403, "You are not this patient's assigned doctor.")


def save_directive(doctor_id: str, patient_id: str, directive: CareDirective) -> dict[str, Any]:
    ensure_assigned_doctor(doctor_id, patient_id)
    return storage.save_care_directive(patient_id, doctor_id, directive.model_dump())
