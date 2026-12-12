"""Slot engine (app/services/appointment_slots.py): same rules as frontend/src/lib/appointments/slots.ts.

Most cases use Asia/Kuala_Lumpur (UTC+8, no daylight saving), so 09:00 local is 01:00Z. 2027-01-04 is a Monday.
"""

from datetime import UTC, date, datetime, time, timedelta

import pytest

from app.services.appointment_slots import (
    AvailabilityException,
    AvailabilityRule,
    Booking,
    SlotSettings,
    as_utc,
    generate_slots,
    get_working_ranges,
    is_within_working_hours,
    js_weekday,
)

KL = "Asia/Kuala_Lumpur"
MONDAY = date(2027, 1, 4)
SUNDAY = date(2027, 1, 3)
# Far enough before MONDAY that min notice never hides anything unless a test moves `now`.
EARLY_NOW = datetime(2026, 12, 20, tzinfo=UTC)


def at(value: str) -> datetime:
    return as_utc(value)


def rule(weekday: int, start: str, end: str) -> AvailabilityRule:
    return AvailabilityRule(weekday, time.fromisoformat(start), time.fromisoformat(end))


def off(day: date, start: str | None = None, end: str | None = None) -> AvailabilityException:
    return AvailabilityException(day, "unavailable", start and time.fromisoformat(start), end and time.fromisoformat(end))


def extra(day: date, start: str, end: str) -> AvailabilityException:
    return AvailabilityException(day, "extra", time.fromisoformat(start), time.fromisoformat(end))


def settings(slot=30, buffer=0, notice=0, window=60) -> SlotSettings:
    return SlotSettings(slot_minutes=slot, buffer_minutes=buffer, min_notice_minutes=notice, booking_window_days=window)


def slot_starts(
    rules,
    exceptions=(),
    appointments=(),
    config=None,
    range_from="2027-01-03T16:00:00Z",  # Monday 00:00 in Kuala Lumpur
    range_to="2027-01-04T16:00:00Z",  # Tuesday 00:00 in Kuala Lumpur
    now=EARLY_NOW,
    time_zone=KL,
    display_time_zone=None,
) -> list[str]:
    days = generate_slots(
        rules=rules,
        exceptions=exceptions,
        appointments=appointments,
        settings=config or settings(),
        time_zone=time_zone,
        range_from=range_from,
        range_to=range_to,
        now=now,
        display_time_zone=display_time_zone,
    )
    return [slot.starts_at.strftime("%H:%M") for day in days for slot in day.slots]


MORNING = [rule(1, "09:00", "12:00")]


# ---------- Weekly rules ----------


def test_weekday_numbers_match_javascript_get_day():
    assert js_weekday(SUNDAY) == 0
    assert js_weekday(MONDAY) == 1
    assert js_weekday(date(2027, 1, 9)) == 6


def test_weekly_rule_is_read_in_the_doctors_timezone():
    days = generate_slots(
        rules=MORNING, exceptions=[], appointments=[], settings=settings(), time_zone=KL,
        range_from="2027-01-03T16:00:00Z", range_to="2027-01-04T16:00:00Z", now=EARLY_NOW,
    )
    assert [day.date for day in days] == [MONDAY]
    slots = days[0].slots
    assert [s.starts_at for s in slots] == [at(f"2027-01-04T0{h}:{m}:00Z") for h in (1, 2, 3) for m in ("00", "30")]
    assert all(s.ends_at - s.starts_at == timedelta(minutes=30) for s in slots)
    assert all(s.starts_at.tzinfo == UTC for s in slots)


def test_no_rule_for_the_weekday_means_no_slots():
    assert slot_starts(MORNING, range_from="2027-01-02T16:00:00Z", range_to="2027-01-03T16:00:00Z") == []


def test_last_slot_must_fit_entirely_before_the_range_ends():
    assert slot_starts([rule(1, "09:00", "10:15")]) == ["01:00", "01:30"]


def test_split_day_rules_give_two_runs_of_slots():
    rules = [rule(1, "09:00", "10:00"), rule(1, "14:00", "15:00")]
    assert slot_starts(rules) == ["01:00", "01:30", "06:00", "06:30"]


def test_overlapping_rules_are_merged_without_duplicate_slots():
    rules = [rule(1, "09:00", "10:30"), rule(1, "10:00", "11:00")]
    assert slot_starts(rules) == ["01:00", "01:30", "02:00", "02:30"]


# ---------- Buffers and existing bookings ----------


def test_buffer_separates_consecutive_slots():
    assert slot_starts([rule(1, "09:00", "10:30")], config=settings(buffer=15)) == ["01:00", "01:45"]


def test_scheduled_booking_hides_its_slot_only():
    booked = [Booking(at("2027-01-04T02:00:00Z"), at("2027-01-04T02:30:00Z"))]
    assert slot_starts(MORNING, appointments=booked) == ["01:00", "01:30", "02:30", "03:00", "03:30"]


def test_back_to_back_slots_next_to_a_booking_stay_open_without_buffer():
    booked = [Booking(at("2027-01-04T01:30:00Z"), at("2027-01-04T02:00:00Z"))]
    assert "01:00" in slot_starts(MORNING, appointments=booked)
    assert "02:00" in slot_starts(MORNING, appointments=booked)


def test_off_grid_booking_hides_every_slot_it_touches():
    booked = [Booking(at("2027-01-04T01:15:00Z"), at("2027-01-04T01:45:00Z"))]
    assert slot_starts(MORNING, appointments=booked) == ["02:00", "02:30", "03:00", "03:30"]


def test_buffer_widens_a_booking_on_both_sides():
    # Grid with a 10-minute buffer: 09:00, 09:40, 10:20, 11:00 (11:40 would end after 12:00).
    booked = [Booking(at("2027-01-04T01:40:00Z"), at("2027-01-04T02:10:00Z"))]
    assert slot_starts(MORNING, config=settings(buffer=10)) == ["01:00", "01:40", "02:20", "03:00"]
    # Busy span is 09:30-10:20: 09:00-09:30 touches it only at the edge, 10:20 starts exactly when it ends.
    assert slot_starts(MORNING, appointments=booked, config=settings(buffer=10)) == ["01:00", "02:20", "03:00"]


@pytest.mark.parametrize("status", ["cancelled", "completed", "no_show"])
def test_only_scheduled_bookings_block_slots(status):
    booked = [Booking(at("2027-01-04T01:00:00Z"), at("2027-01-04T01:30:00Z"), status)]
    assert slot_starts(MORNING, appointments=booked)[0] == "01:00"


# ---------- Exceptions ----------


def test_full_day_unavailable_clears_weekly_hours():
    assert slot_starts(MORNING, exceptions=[off(MONDAY)]) == []


def test_full_day_unavailable_keeps_extra_hours_on_the_same_date():
    exceptions = [off(MONDAY), extra(MONDAY, "14:00", "15:00")]
    assert slot_starts(MORNING, exceptions=exceptions) == ["06:00", "06:30"]
    # Order of the exceptions does not matter.
    assert slot_starts(MORNING, exceptions=list(reversed(exceptions))) == ["06:00", "06:30"]


def test_timed_unavailable_subtracts_its_range():
    assert slot_starts(MORNING, exceptions=[off(MONDAY, "10:00", "11:00")]) == ["01:00", "01:30", "03:00", "03:30"]


def test_timed_unavailable_mid_slot_restarts_the_grid_after_it():
    ranges = get_working_ranges(MONDAY, MORNING, [off(MONDAY, "09:45", "10:15")], KL)
    assert ranges == [
        (at("2027-01-04T01:00:00Z"), at("2027-01-04T01:45:00Z")),
        (at("2027-01-04T02:15:00Z"), at("2027-01-04T04:00:00Z")),
    ]
    assert slot_starts(MORNING, exceptions=[off(MONDAY, "09:45", "10:15")]) == ["01:00", "02:15", "02:45", "03:15"]


def test_extra_hours_open_a_day_without_rules():
    assert get_working_ranges(SUNDAY, MORNING, [extra(SUNDAY, "10:00", "11:00")], KL) == [
        (at("2027-01-03T02:00:00Z"), at("2027-01-03T03:00:00Z")),
    ]


def test_extra_hours_merge_with_overlapping_weekly_hours():
    ranges = get_working_ranges(MONDAY, MORNING, [extra(MONDAY, "11:30", "13:00")], KL)
    assert ranges == [(at("2027-01-04T01:00:00Z"), at("2027-01-04T05:00:00Z"))]


def test_timed_unavailable_also_removes_extra_hours():
    exceptions = [extra(MONDAY, "14:00", "16:00"), off(MONDAY, "14:00", "15:00")]
    assert get_working_ranges(MONDAY, [], exceptions, KL) == [(at("2027-01-04T07:00:00Z"), at("2027-01-04T08:00:00Z"))]


def test_exceptions_on_other_dates_are_ignored():
    assert len(slot_starts(MORNING, exceptions=[off(MONDAY + timedelta(days=7))])) == 6


def test_accepts_strings_like_the_database_and_api_send():
    exceptions = [AvailabilityException("2027-01-04", "unavailable", "10:00", "11:00")]
    rules = [AvailabilityRule(1, "09:00", "12:00")]
    assert get_working_ranges("2027-01-04", rules, exceptions, KL) == get_working_ranges(
        MONDAY, MORNING, [off(MONDAY, "10:00", "11:00")], KL
    )


# ---------- Minimum notice, booking window, requested range ----------


def test_slot_starting_exactly_at_min_notice_is_offered():
    now = at("2027-01-04T00:00:00Z")  # 08:00 local; 60 min notice makes 09:00 the earliest start
    assert slot_starts(MORNING, config=settings(notice=60), now=now)[0] == "01:00"


def test_slot_starting_one_minute_inside_min_notice_is_hidden():
    now = at("2027-01-04T00:01:00Z")
    assert slot_starts(MORNING, config=settings(notice=60), now=now)[0] == "01:30"


def test_slot_starting_exactly_at_the_end_of_the_booking_window_is_offered():
    now = at("2026-12-28T01:00:00Z")  # exactly 7 days before Monday 09:00 local
    assert slot_starts(MORNING, config=settings(window=7), now=now) == ["01:00"]


def test_slot_starting_after_the_booking_window_is_hidden():
    now = at("2026-12-28T00:59:00Z")
    assert slot_starts(MORNING, config=settings(window=7), now=now) == []


def test_requested_range_includes_its_start_and_excludes_its_end():
    starts = slot_starts(MORNING, range_from="2027-01-04T01:30:00Z", range_to="2027-01-04T03:00:00Z")
    assert starts == ["01:30", "02:00", "02:30"]


def test_empty_or_reversed_range_and_zero_slot_length_give_nothing():
    assert slot_starts(MORNING, range_from="2027-01-04T03:00:00Z", range_to="2027-01-04T03:00:00Z") == []
    assert slot_starts(MORNING, range_from="2027-01-04T04:00:00Z", range_to="2027-01-04T01:00:00Z") == []
    assert slot_starts(MORNING, config=settings(slot=0)) == []


def test_naive_datetimes_are_refused():
    with pytest.raises(ValueError):
        slot_starts(MORNING, now=datetime(2026, 12, 20))


# ---------- Midnight and timezone boundaries ----------


def test_slots_are_grouped_by_date_in_the_display_timezone():
    early = [rule(1, "07:00", "09:00")]  # 23:00Z Sunday to 01:00Z Monday
    days = generate_slots(
        rules=early, exceptions=[], appointments=[], settings=settings(), time_zone=KL,
        range_from="2027-01-03T00:00:00Z", range_to="2027-01-05T00:00:00Z", now=EARLY_NOW,
        display_time_zone="UTC",
    )
    assert [(day.date, len(day.slots)) for day in days] == [(SUNDAY, 2), (MONDAY, 2)]
    doctor_view = generate_slots(
        rules=early, exceptions=[], appointments=[], settings=settings(), time_zone=KL,
        range_from="2027-01-03T00:00:00Z", range_to="2027-01-05T00:00:00Z", now=EARLY_NOW,
    )
    assert [(day.date, len(day.slots)) for day in doctor_view] == [(MONDAY, 4)]


def test_requested_utc_day_finds_slots_from_the_doctors_next_local_day():
    # Sunday in UTC ends at 08:00 Monday in Kuala Lumpur; Monday 07:00-08:00 local must still be found.
    starts = slot_starts(
        [rule(1, "07:00", "08:00")], range_from="2027-01-03T00:00:00Z", range_to="2027-01-04T00:00:00Z",
        display_time_zone="UTC",
    )
    assert starts == ["23:00", "23:30"]


def test_doctor_behind_utc_keeps_late_evening_slots_on_their_local_date():
    # New York, winter (UTC-5): Monday 20:00-21:00 local is Tuesday 01:00-02:00 UTC.
    days = generate_slots(
        rules=[rule(1, "20:00", "21:00")], exceptions=[], appointments=[], settings=settings(),
        time_zone="America/New_York", range_from="2027-01-04T05:00:00Z", range_to="2027-01-05T05:00:00Z",
        now=EARLY_NOW,
    )
    assert [(day.date, [s.starts_at for s in day.slots]) for day in days] == [
        (MONDAY, [at("2027-01-05T01:00:00Z"), at("2027-01-05T01:30:00Z")]),
    ]


def test_weekly_rule_follows_daylight_saving_change():
    # US clocks go forward on Sunday 2027-03-14: 09:00 New York is 14:00Z the week before, 13:00Z after.
    rules = [rule(1, "09:00", "09:30")]
    common = {"time_zone": "America/New_York", "config": settings(window=365)}
    before = slot_starts(rules, range_from="2027-03-08T00:00:00Z", range_to="2027-03-09T00:00:00Z", **common)
    after = slot_starts(rules, range_from="2027-03-15T00:00:00Z", range_to="2027-03-16T00:00:00Z", **common)
    assert (before, after) == (["14:00"], ["13:00"])


def test_slot_across_the_spring_forward_gap_is_an_hour_shorter_in_utc():
    # 01:00-03:00 local on the change day only lasts one real hour (02:00-03:00 does not exist).
    ranges = get_working_ranges(date(2027, 3, 14), [rule(0, "01:00", "03:00")], [], "America/New_York")
    assert ranges == [(at("2027-03-14T06:00:00Z"), at("2027-03-14T07:00:00Z"))]


# ---------- is_within_working_hours ----------


def test_booking_inside_working_hours():
    assert is_within_working_hours("2027-01-04T01:00:00Z", "2027-01-04T01:30:00Z", MORNING, [], KL)


def test_booking_ending_exactly_at_closing_time_is_inside():
    assert is_within_working_hours("2027-01-04T03:30:00Z", "2027-01-04T04:00:00Z", MORNING, [], KL)


def test_booking_running_past_closing_time_is_outside():
    assert not is_within_working_hours("2027-01-04T03:45:00Z", "2027-01-04T04:15:00Z", MORNING, [], KL)


def test_booking_straddling_a_timed_unavailable_range_is_outside():
    exceptions = [off(MONDAY, "10:00", "11:00")]
    assert not is_within_working_hours("2027-01-04T01:45:00Z", "2027-01-04T02:15:00Z", MORNING, exceptions, KL)


def test_booking_on_a_blocked_day_is_outside_unless_extra_hours_cover_it():
    booking = ("2027-01-04T06:00:00Z", "2027-01-04T06:30:00Z")  # 14:00 local
    assert not is_within_working_hours(*booking, [rule(1, "14:00", "15:00")], [off(MONDAY)], KL)
    assert is_within_working_hours(*booking, [], [off(MONDAY), extra(MONDAY, "14:00", "15:00")], KL)


def test_booking_uses_its_start_date_in_the_doctors_timezone():
    # 16:30Z Sunday is 00:30 Monday in Kuala Lumpur, covered by a Monday rule, not a Sunday one.
    booking = ("2027-01-03T16:30:00Z", "2027-01-03T17:00:00Z")
    assert is_within_working_hours(*booking, [rule(1, "00:00", "02:00")], [], KL)
    assert not is_within_working_hours(*booking, [rule(0, "00:00", "23:59")], [], KL)
