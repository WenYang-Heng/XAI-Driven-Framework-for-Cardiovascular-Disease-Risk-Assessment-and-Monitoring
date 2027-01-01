"""Questions about the patient's own records, answered by the app itself: no AI and no guideline search (stage 8, commit 6).

`find()` recognises them with fixed rules; `answer()` writes the reply from `chatbot_records`. An answer of None means the
question needs advice after all (for example "can I exercise?" with no limit saved), so the normal route takes over.
"""

import re
from datetime import datetime, timedelta
from typing import Any

from app.services import chatbot_records as records_module
from app.services.action_plan_factors import same_encounter_bp
from app.services.chatbot_numbers import check_in_date, patient_now, to_patient_time
from app.services import patient_model
from app.services.chatbot_records import Limits, Records, Unavailable, factors_of, is_comparable, is_current_score, moment_of, tehran_of
from app.services.chatbot_router import normalise, route
from app.services.chatbot_teaching import OWN_LIPID_PART
from app.services.chatbot_what_if_view import describe_change, percent_label, whole
from app.services.lab_units import cholesterol_text, glucose_text
from app.services.patient_targets import BMI_GOAL, bmi_for, bp_target_for

# ---------- which question ----------

_MY = r"(?:my|the)"
_RESULT = r"(?:risk|risk score|score|results?|estimate|percentage|check-?in|assessment|risk result|risk estimate|heart risk)"
_READING = r"(?:bmi|blood pressure|bp|cholesterol|weight|blood sugar|blood glucose|glucose|height)"
_PLAN = r"(?:action )?plan"
_PATTERNS: tuple[tuple[str, str], ...] = (
    ("today", r"^(?!.*\b(?:remind me to|set|bp|blood pressure|measured?|ate|eat|walked|feel\w*|pain)\b).*(?:\b(?:do|doing|plan|planned|list|tasks?|actions?|goals?|looks? like|supposed|meant|schedule\w*)\b.*\btoday\b|\btoday\b.*\b(?:do|doing|plan|planned|list|tasks?|actions?|goals?|supposed|meant)\b)"),
    ("risk_change", rf"\b(?:has|have|did|is) {_MY} (?:\w+ )?{_RESULT}\b.*\b(?:improv\w*|chang\w*|better|worse|gone|go|went|going|increas\w*|decreas\w*|drop\w*|ris\w+|lower|higher)\b"
                    rf"|\b(?:did|have) i improved?\b|\b(?:better|worse|changed?|improved?)\b.*\b(?:compared (?:to|with)|than|since) (?:my |the )?(?:last|previous|before)\b|\bany (?:change|improvement)s?\b.*\b(?:since|check-?in|risk|score)\b|\bam i doing better\b|\bam i (?:improving|getting better|getting worse)\b|\bcompare\b.*\b(?:check-?ins?|results?|assessments?|scores?|last|previous)\b|\bwhy did {_MY} (?:risk|score|estimate|percentage)\b.*\b(?:go|change|rise|drop|increase)\b"),
    ("why_risk", rf"\bbehind (?:my|this|the) (?:\w+ )?(?:risk|score|estimate|result)\b|^why\b.*\bmy (?:risk|score|estimate)\b|\b(?:affects?|raises?|matters?)\b.*\bmy (?:risk|score|estimate)\b.*\b(?:most|more)\b|\bwhy (?:is|am|was|do) (?:{_MY} )?(?:\w+ )?(?:risk|score|estimate|percentage|i)\b.*\b(?:high|moderate|low|level|category|group|this|so|raised|risk)\b"
                 rf"|\b(?:what|which) (?:is|are|was) (?:my (?:main |top |biggest |changeable )*risk factors?|(?:raising|pushing|increasing|driving|causing|affecting|making) my (?:risk|score|estimate)(?: up)?)\b|\bwhat (?:makes|made|raises|raised|causes|caused|contributes? to|contributed to) my (?:risk|score|estimate)\b|\bwhat's (?:raising|pushing|increasing|driving|making|affecting) my (?:risk|score|estimate)\b|\bmy (?:main|top|biggest) risk (?:factors?|drivers?)\b|\bwhich of my habits\b"),
    ("missing", r"\bmissing (?:values?|inputs?|answers?|information)\b.*\b(?:should i|do i|are|did i)\b|\bwhat (?:is|did i leave|values? (?:are|is)) (?:missing|out)\b|\b(?:should|do) i\b.*\bmissing (?:values?|inputs?)\b"),
    ("my_reading", rf"\b(?:what|which|show|tell|pull|check|see|remind)\b.*\b{_READING}\b.*\b(?:i (?:gave|put|entered|keyed|key in|typed|reported|had)|did i|last (?:time|check-?in)|come out|came out|on record|saved)\b|\b(?:what|whats|what's|tell me|show me|remind me of)\b(?: (?:is|was|are|were|about))?(?: me)? my (?:(?:last|latest|current|saved|recorded|actual|fasting) )*(?:total )?{_READING}(?: (?:reading|level|number|value|result))?s?(?: (?:now|today|last time|at my last check-?in|was|is))?[\s?.!]*$|\bremind me what my {_READING} (?:is|was)\b|\bwhat {_READING} did i (?:enter|put|give|report)\b|^my (?:last|latest|current|saved)? ?{_READING}(?: (?:reading|level))?(?: (?:from|at|in) (?:my |the )?(?:last|latest) .*)?[\s?.!]*$|^is my {_READING}(?: (?:reading|level))? (?:too )?(?:high|low|normal|healthy|ok|okay|good|bad)[\s?.!]*$"),
    ("my_lipid_part", OWN_LIPID_PART),
    ("progress", rf"\b(?:am i|i am|i'm) (?:progressing|doing with (?:my|the) {_PLAN}|on track)\b|\bhow (?:am i doing|(?:is|'s) my progress)\b|\bmy progress\b|\b(?:have|did) i (?:completed?|finish(?:ed)?|done|do|met|meet|reach(?:ed)?)\b.*\b(?:goals?|actions?|tasks?|plan)\b|\bhow many (?:goals?|actions?|tasks?)\b.*\b(?:done|completed?|finished)\b"),
    ("doctor", r"\b(?:what|did|has|have|does)\b.*\b(?:doctor|dr|clinician)\b(?: \w+){0,2} (?:recommend\w*|say|said|advise\w*|suggest\w*|tell|told|want me|approv\w*|review\w*|leave|left|add\w*|write|written|note\w*|change\w*|check(?:ed)?)\b|\b(?:notes?|instructions?|advice|recommendations?) (?:from|by) (?:my |the )?(?:doctor|dr)\b|\b(?:doctor|dr)'?s? (?:notes?|instructions?|advice|recommendations?|review)\b|\bplan (?:been )?(?:reviewed|approved)\b"),
    ("exercise", r"^(?:so |and |but )?(?:can|could|may|should|is it (?:safe|ok|okay|fine|alright)(?: for me)?(?: to)?|am i (?:allowed|able|ok|fit)(?: to)?)\b(?: i)?(?: \w+){0,3} (?:exercis\w*|work ?out|working out|jog\w*|run|running|go to the gym|be (?:more )?active|physical activity|play (?:sports?|badminton|football)|swim\w*|cycl\w*|lift weights)\b(?! (?:after|before|while|during))"),
    ("action_examples", r"\b(?:examples?|ideas?|samples?)\b.*\b(?:action|plan|step|goal|task)\b"),
    ("action_easier", rf"\b(?:smaller|simpler|easier|lighter|shorter)\b.*\b(?:for|of|than)\b.*\b(?:action|plan|step|goal|task)\b|\b(?:make|making)\b.*\b(?:this|it|that|action|plan|step|goal|task)\b.*\beasier\b|\b(?:action|{_PLAN}|goal|step)s? (?:is|are|feels?|seems?) (?:too |so |very )?(?:hard|difficult|much)\b"),
    ("today", rf"\bwhat (?:should|can|do|must) i (?:need to |have to )?do today\b|\bwhat(?:'s| is| are)?\b.*\b(?:for|on|due|planned|scheduled|{_PLAN})\b.*\btoday\b|\btoday's (?:actions?|{_PLAN}|tasks?|goals?)\b|\banything (?:to do|for me|planned|on) today\b|\bdo i (?:need|have) to do\b.*\btoday\b"),
    ("first_action", r"\bwhich (?:one of )?(?:my )?(?:action|task|goal|step|plan)s?\b.*\b(?:start|first|begin|priority|important|matters? most)\b|\bfirst (?:thing|step|action)\b.*\b(?:should|plan|do)\b|\bwhat should i (?:focus on|start with|do) first\b|\bwhere (?:should|do|can) i (?:start|begin)\b|\bmost important (?:thing|action|step|change)\b|\bmy (?:first|top) (?:action|priority|step)\b|^what to do first\b"),
    ("plan", rf"\b(?:what(?:'s| is| are)?|show|list|see|explain|summari[sz]e|read|tell me about|go through|describe)\b(?: \w+){{0,4}}? (?:my|this|the|saved) (?:\w+ )?(?:{_PLAN}|actions|goals|action items)\b(?! (?:page|work))|\bdo i have (?:a|an) (?:action )?plan\b|\bwhat (?:goals|actions) (?:do i have|are in)\b|\bwhat are my (?:goals|actions)\b"),
    ("reminders", r"\b(?:what|which|show|list|see|any|how many|do i have)\b.*\breminders?\b(?!.*\b(?:work|mean|for)\b)|\breminders? (?:are |is )?(?:due|coming up|today|set)\b|\bwhen(?:'s| is) my next reminder\b"),
    ("my_doctor", r"\bwho(?:'s| is) my (?:doctor|dr|clinician)\b|\bwhat(?:'s| is) my doctor's name\b|\bdo i have a doctor\b|\bwhich doctor (?:do i have|am i)\b"),
    ("appointment", r"^(?!.*\b(?:ask|bring|prepare|expect)\b).*\b(?:when|what time|what|which day|where)\b.*\b(?:next|upcoming|my) (?:\w+ )?(?:appointments?|visits?|bookings?|consultation)\b(?!.*\b(?:ask|bring|prepare|expect)\b)|\b(?:do i have|have i got|are there|show|list|any)\b.*\b(?:appointments?|visits?|bookings?)\b|\bwhen (?:am i|do i|will i) (?:see|seeing|meet|meeting)\b.*\b(?:doctor|dr)\b|\bwhen is my (?:appointment|visit|booking)\b|\bwho (?:will|am) i (?:be )?(?:see|seeing|meet|meeting)\b"),
    ("latest_risk", rf"\bwhat(?:'s| is| was| does)?\b(?: \w+)?? my (?:latest |last |current |newest |new |saved |own )?(?:\d+(?:\.\d+)?% )?(?:cvd |heart |estimated )?(?:{_RESULT}|risk (?:category|level))\b(?! factors?)"
                    rf"|\b(?:summari[sz]e|show|tell me|explain|go through|see)\b(?: \w+){{0,3}}? my (?:\w+ )?(?:{_RESULT}|risk category)\b|\bhow risky am i\b|^how (?:to|do i|can i) (?:know|see|find|check|get|view) my (?:risk|score|results?|estimate)\b|\bmy (?:latest|current|last) (?:number|figure)\b|\blast time(?:'s)? results?\b|\bhow (?:high|bad|good) is my (?:risk|score|results?|estimate)\b|^my (?:latest |current )?(?:risk|risk score|score|result)[\s?.!]*$|\bam i (?:at |in the )?(?:a )?(?:high|moderate|low)(?: risk| group)?\b"),
)
_COMPILED = tuple((name, re.compile(pattern)) for name, pattern in _PATTERNS)
_HOW_TO = re.compile(r"^(?:how (?:do|can|should|to)|can you help me)\b.*\b(?:lower|reduce|improve|create|make (?:a|an|my) (?:new )?(?:action )?plan|set|book|cancel|change|take)\b")


# How the app works, a change to a record, or an opinion: not a request to see one.
_NOT_A_LOOKUP = re.compile(
    r"^(?:how (?:do|can|could|should|to)|can (?:you|i|we)|could (?:you|i)|help|i want|please (?:set|add|book|cancel|change)|why|should|does|do you)\b|\b(?:set(?! up)|sett?ing|create|add|make|cancel|change|edit|delete|remove|turn (?:on|off)|book|resched\w*"
    r"|postpone|move|arrange|swap|replace|repeat|snooze|mean|means|work|works|working|cost|ask|bring|prepare|use|useful|remind me to|too (?:hard|many|much)|difficult|hard|sure|accurate|accuracy|trust|confidence|worr\w+|scared|normal|bad|good|a lot"
    r"|missed|finished|done|how long|new)\b|\d+ ?(?:%|percent|out of)"
)


def find(message: str) -> str | None:
    """Which record the question asks for, or None."""
    text = normalise(message)
    if _HOW_TO.search(text) and "easier" not in text:
        return None
    return next((name for name, pattern in _COMPILED if pattern.search(text)), None) or _by_subject(text)


def _by_subject(text: str) -> str | None:
    """No known wording matched. A question about one of the patient's own records shows that record, unless it asks how something
    works or wants it changed: seeing the record is more use than general text that knows nothing about it."""
    if _NOT_A_LOOKUP.search(text):
        return None
    about = route(text)
    if about.intent == "reminder":
        return "reminders"
    if about.intent == "appointment":
        return "appointment"
    if about.intent == "action_plan":
        return "doctor" if re.search(r"\b(?:doctor|dr|clinician)\b", text) else "first_action" if re.search(r"\b(?:first|start|begin|important|priority)\b", text) else "plan"
    if about.intent == "assessment" and re.search(r"\b(?:my|latest|last|current)\b", text) and len(text.split()) <= 12:
        if re.search(r"\b(?:factors?|behind|reasons?|causes?|causing|because|drivers?|makes?|making|affects?|affecting)\b", text):
            return "why_risk"
        if re.search(r"\b(?:improve\w*|better|worse|change\w*|before|previous|compared?|trend)\b", text):
            return "risk_change"
        return None if about.search else "latest_risk"
    return None


# What "why?" and "tell me more" mean after one of these answers; None means there is nothing more to look up.
WHY_AFTER = {"latest_risk": "why_risk", "risk_change": "why_risk", "first_action": "action_why", "today": "action_why", "plan": "action_why"}
MORE_AFTER = {"latest_risk": "why_risk", "risk_change": "why_risk", "first_action": "action_easier", "plan": "first_action", "today": "first_action", "action_examples": "action_easier"}
EXAMPLES_AFTER = {"first_action": "action_examples", "today": "action_examples", "plan": "action_examples", "action_easier": "action_examples"}

# ---------- replies ----------

SIGN_IN = "I can only look at your own records while you are signed in as a patient. Please sign in and ask again."
NO_CHECK_IN = (
    "You don't have a risk score yet. To get one, take the risk assessment: it asks about your age, blood pressure, "
    "cholesterol, smoking and weight, and you can choose 'Not sure' for values you don't know."
)
NO_TEHRAN_CHECK_IN = (
    "You don't have a risk score yet. To get one, take the risk assessment. It asks for exact values: your blood pressure, and total "
    "cholesterol, HDL cholesterol and fasting glucose from a blood test, together with your age, smoking and health history."
)


def no_check_in() -> str:
    return NO_TEHRAN_CHECK_IN if patient_model.uses_tehran() else NO_CHECK_IN


NOT_A_DIAGNOSIS = "This is an estimate, not a diagnosis."
BANDS = {"low": "low (under 10%)", "moderate": "moderate (10% to under 20%)", "high": "high (20% or more)"}
SAFETY_FACTORS = ("bp_urgent", "high_risk", "activity_safety")
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
LIGHT_ONLY = "Keep activity light for now, and talk to your doctor before you start any new exercise."


def answer(name: str, records: Records, page_context: dict[str, Any], message: str = "") -> str | None:
    try:
        return _ANSWERS[name](records, page_context, message)
    except Unavailable as error:
        return unavailable(error.what)


def unavailable(what: str) -> str:
    return f"I can't load your saved {what} right now, so I can't answer that. Please try again in a few minutes."


def safety_text(limits: Limits) -> str | None:
    """The fixed guidance for a very high reading, a limit on exercise, or a check that failed. Wording follows the action plan."""
    date = check_in_date(limits.checked_on)
    saved = f"Your last saved blood pressure reading{f', on {date},' if date else ''} was {limits.reading}" if limits.reading else "Your last saved blood pressure reading is very high"
    if limits.urgent:
        return (
            f"{saved}. A reading at this level needs medical review without delay. Please go to a clinic or emergency department now and ask "
            "for a repeat check. If you feel unwell, call 999. Lifestyle changes can wait until a doctor has seen you."
        )
    if limits.reason == "very_high_blood_pressure":
        when = limits.follow_up or "soon"
        return f"{saved}, which is very high. Please see a doctor {when}, and don't start new exercise until they tell you it is safe."
    if limits.reason == "warning_sign":
        return (
            "You reported a warning sign in your action plan, or said a doctor told you to avoid exercise. Please see a doctor before you start any exercise. "
            "If you have chest pain, fainting or trouble breathing now, call 999."
        )
    if limits.exercise == "off" and limits.reason == "doctor_instruction":
        return "Your doctor asked you not to start new exercise for now. Ask them when it's safe to start."
    if limits.exercise == "off":
        return "I couldn't check your saved safety limits, so please ask your doctor before you start any new exercise."
    if limits.exercise == "light":
        reason = {
            "screening_answer": "You answered yes to a health question in your action plan. ",
            "doctor_instruction": "Your doctor set your activity level to light. ",
            "high_estimated_risk": "Your risk category is High. ",
        }.get(limits.reason or "", "")
        return reason + LIGHT_ONLY
    return None


def needs_review_now(systolic: float | None, diastolic: float | None) -> bool:
    return same_encounter_bp({"systolic_bp": systolic, "diastolic_bp": diastolic})


def stated_reading_text(systolic: float | None, diastolic: float | None, someone_else: bool = False) -> str | None:
    """For a very high blood pressure typed into the chat (`chatbot_readings`): the same bands and advice as for a saved reading."""
    top, bottom = systolic or 0, diastolic or 0
    reading = f"{top:g}/{bottom:g} mmHg" if top and bottom else f"{top:g} (top number)" if top else f"{bottom:g} (bottom number)"
    if needs_review_now(systolic, diastolic):
        if someone_else:
            return (
                f"If their blood pressure is {reading} now, they need medical review without delay. Please take them to a clinic or emergency department now and "
                "ask for a repeat check. If they feel unwell, call 999."
            )
        return (
            f"If your blood pressure is {reading} now, you need medical review without delay. Please go to a clinic or emergency department now and "
            "ask for a repeat check. If you feel unwell, call 999."
        )
    if top >= 180 or bottom >= 110:
        if someone_else:
            return f"If their blood pressure is {reading}, that is very high. They should see a doctor within one week, or sooner if they feel unwell, and not start new exercise until the doctor says it is safe."
        return f"If your blood pressure is {reading}, that is very high. Please see a doctor within one week, or sooner if you feel unwell, and don't start new exercise until they tell you it is safe."
    return None


def _explained(latest: dict[str, Any]) -> str:
    """The messages shown with a Tehran result (diabetes, earlier disease, age): why the category or the percentage is what it is."""
    return " ".join(alert["message"] for alert in (tehran_of(latest) or {}).get("alerts") or [] if alert.get("code") != "very_high_blood_pressure")


def _no_percentage(records: Records, latest: dict[str, Any]) -> str:
    high = "Your risk category is High. " if latest.get("risk_category") == "high" else ""
    return _with_safety(records, f"Your latest check-in, on {check_in_date(moment_of(latest))}, has no percentage. {high}{_explained(latest)}")


def _tehran_result(latest: dict[str, Any], percentage: float) -> str:
    people = "fewer than 1" if percentage < 0.5 else f"about {whole(percentage)}"
    group = BANDS.get(str(latest.get("risk_category")), "estimated")
    if latest.get("risk_category") == "high" and percentage < 20:
        group = "High"  # from a rule, so not "20% or more"
    explained = _explained(latest)
    return (
        f"Your latest check-in, on {check_in_date(moment_of(latest))}, estimated a {percent_label(percentage)} chance of coronary heart disease, such as a heart "
        f"attack, or a stroke in the next 10 years: {people} in 100 people with similar answers. Your risk category is {group}. "
        f"{explained + ' ' if explained else ''}{NOT_A_DIAGNOSIS}"
    )


def _latest_risk(records: Records, page_context: dict[str, Any], _message: str) -> str:
    latest = records.latest
    if latest is None:
        return no_check_in()
    if latest.get("risk_score") is None:
        return _no_percentage(records, latest)
    percentage = float(latest["risk_score"]) * 100
    date = check_in_date(moment_of(latest))
    if not is_current_score(latest):
        reply = (
            f"Your latest check-in{f', on {date},' if date else ''} gave {percent_label(percentage)}, but it was scored by an older version of this score. "
            "Please take the risk assessment again for a current estimate."
        )
    elif tehran_of(latest):
        reply = _tehran_result(latest, percentage)
    else:
        people = "Fewer than 1" if percentage < 0.5 else f"About {whole(percentage)}"
        reply = (
            f"Your latest check-in{f', on {date},' if date else ''} estimated a {percent_label(percentage)} chance of a heart attack or stroke in the next 10 years. "
            f"That is in the {BANDS.get(str(latest.get('risk_category')), 'estimated')} group: {people[0].lower() + people[1:]} in 100 people with similar answers would have one. {NOT_A_DIAGNOSIS}"
        )
    opened = _opened_check_in(records, page_context)
    if opened and opened.get("risk_score") is not None:
        reply += f"\n\nThe past check-in you have open, from {check_in_date(moment_of(opened))}, gave {percent_label(float(opened['risk_score']) * 100)}. Use the latest one for decisions about today."
    return _with_safety(records, reply)


def _opened_check_in(records: Records, page_context: dict[str, Any]) -> dict[str, Any] | None:
    """The older check-in open on the page. The page only says which one; its figures come from the saved record."""
    if page_context.get("assessment_status") != "past":
        return None
    opened = str(page_context.get("assessment_date") or "")
    return next((item for item in records.check_ins[1:] if _same_moment(moment_of(item), opened)), None)


def _same_moment(saved: Any, sent: str) -> bool:
    first, second = to_patient_time(saved), to_patient_time(sent)
    return first is not None and second is not None and abs((first - second).total_seconds()) < 1


def _risk_change(records: Records, _page: dict[str, Any], _message: str) -> str:
    latest = records.latest
    if latest is None:
        return no_check_in()
    if latest.get("risk_score") is None:
        return f"{_no_percentage(records, latest)}\n\nSo there is no change in your estimate to show."
    if not is_current_score(latest):
        return "Your latest check-in was scored by an older version of this score, so it can't be compared. Please take the risk assessment again."
    earlier = next((item for item in records.check_ins[1:] if is_comparable(latest, item)), None)
    if earlier is None:
        note = " Your earlier ones used an older version of this score, which can't be compared." if len(records.check_ins) > 1 else ""
        return f"You have one check-in with the current score, so there is nothing to compare it with yet.{note} Take the assessment again after a few weeks to see a change."
    before, after = float(earlier["risk_score"]) * 100, float(latest["risk_score"]) * 100
    text, direction = describe_change(before, after)
    dates = _labels(earlier, latest)
    if direction == 0:
        reply = f"Your estimate has stayed at {percent_label(after)} between your check-ins on {dates[0]} and {dates[1]}."
    else:
        reply = f"Your estimate went {'down' if direction < 0 else 'up'} from {percent_label(before)} ({dates[0]}) to {percent_label(after)} ({dates[1]}): {text[0].lower() + text[1:]}."
    old, new = ({item.get("key"): item for item in factors_of(row)} for row in (earlier, latest))
    gone, added = [old[key]["label"] for key in old if key not in new], [new[key]["label"] for key in new if key not in old]
    if gone:
        reply += f"\n\nNo longer raising it: {'; '.join(gone)}."
    if added:
        reply += f"\n\nNow raising it: {'; '.join(added)}."
    return _with_safety(records, f"{reply}\n\nThis compares two estimates from the same score. It does not show what caused the change.")


def _labels(earlier: dict[str, Any], latest: dict[str, Any]) -> tuple[str, str]:
    """The two dates, with the time as well when both check-ins were on one day."""
    dates = [check_in_date(moment_of(item)) or "an earlier date" for item in (earlier, latest)]
    if dates[0] == dates[1]:
        dates = [f"{date} at {_clock(to_patient_time(moment_of(item)))}" if to_patient_time(moment_of(item)) else date for date, item in zip(dates, (earlier, latest))]
    return dates[0], dates[1]


def _why_risk(records: Records, _page: dict[str, Any], _message: str) -> str:
    latest = records.latest
    if latest is None:
        return no_check_in()
    if latest.get("risk_score") is None:
        return _no_percentage(records, latest)
    factors = factors_of(latest)
    if not is_current_score(latest):
        return "Your latest check-in was scored by an older version of this score. Please take the risk assessment again to see what is raising your estimate."
    if model := tehran_of(latest):
        return _with_safety(records, _tehran_reasons(latest, model, factors))
    if not factors:
        return _with_safety(records, "None of the factors this score uses are raising your estimate in your latest check-in.")
    lines = "\n".join(f"- {item['label']}{' (you can change this)' if item.get('changeable') else ''}" for item in factors)
    return _with_safety(
        records,
        f"These raised your {percent_label(float(latest['risk_score']) * 100)} estimate in your check-in on {check_in_date(moment_of(latest))}, biggest first:\n\n{lines}\n\n"
        "They explain the score, not the cause of any illness.",
    )


def _tehran_reasons(latest: dict[str, Any], model: dict[str, Any], factors: list[dict[str, Any]]) -> str:
    estimate = percent_label(float(latest["risk_score"]) * 100)
    typical = f" ({percent_label(float(model['typical_risk']) * 100)})" if model.get("typical_risk") is not None else ""
    if factors:
        lines = "\n".join(f"- {item['label']}: {item['reading'][0].lower() + item['reading'][1:]}" for item in factors)
        found = f"These raise your {estimate} estimate above that of a typical person of your age and sex{typical}, biggest first:\n\n{lines}\n\n"
    else:
        found = f"No individual factor stands out as a major contributor to your {estimate} estimate. "
    explained = _explained(latest)
    return f"{found}Your age and sex are part of the estimate too. {explained + ' ' if explained else ''}This explains the estimate, not the cause of any illness."


def _missing(records: Records, _page: dict[str, Any], _message: str) -> str:
    latest = records.latest
    if latest is None:
        return no_check_in()
    names = {"cholesterol": "total cholesterol", "diastolic_bp": "the bottom blood pressure number", "bmi": "height or weight", "glucose": "blood sugar",
             "hypertension_diagnosis": "whether a doctor has told you that you have high blood pressure", "cigarettes_per_day": "how many cigarettes a day"}
    missing = [names.get(str(item), str(item).replace("_", " ")) for item in latest.get("missing_inputs") or []]
    if not missing:
        return "Nothing is missing from your latest check-in."
    return f"Your latest check-in is missing: {', '.join(missing)}. The score counts an unknown answer as not raising your risk, so your real estimate could be higher. A clinic or pharmacy can check these, and you can then take the assessment again."


READINGS = (
    ("bmi", r"\bbmi\b"), ("blood_pressure", r"\b(?:blood pressure|bp)\b"), ("cholesterol", r"\bcholesterol\b"),
    ("glucose", r"\b(?:blood sugar|glucose)\b"), ("weight", r"\bweight\b"), ("height", r"\bheight\b"),
)


def reading_text(name: str, check_in: dict[str, Any]) -> str | None:
    """One saved measurement, e.g. "150/92 mmHg". None when it was not entered."""
    height, weight = check_in.get("height_cm"), check_in.get("weight")
    if name == "bmi":
        bmi = bmi_for(float(weight), float(height)) if weight and height else None
        return f"{bmi:.1f}" if bmi else None
    if name == "blood_pressure":
        return records_module.bp_reading(check_in) or _category(check_in.get("bp_category"))
    if name == "cholesterol":
        total = check_in.get("total_cholesterol")
        ranges = {"normal": "normal (under 5.2 mmol/L)", "above_normal": "above normal (5.2 to 6.1 mmol/L)", "well_above_normal": "well above normal (6.2 mmol/L or more)"}
        return cholesterol_text(total) if total else ranges.get(str(check_in.get("cholesterol_category")))
    if name == "glucose":
        if check_in.get("fasting_glucose") is not None:
            return f"{glucose_text(check_in['fasting_glucose'])} (fasting)"
        ranges = {"normal": "normal (under 5.6 mmol/L fasting)", "above_normal": "above normal (5.6 to 6.9 mmol/L fasting)", "well_above_normal": "well above normal (7.0 mmol/L or more fasting)"}
        return ranges.get(str(check_in.get("glucose_category")))
    if name == "weight":
        return f"{float(weight):g} kg" if weight else _category(check_in.get("weight_category"))
    return f"{float(height):g} cm" if height else None


def _category(value: Any) -> str | None:
    return str(value).replace("_", " ") if value and value not in ("unknown", "unsure") else None


def asked_readings(message: str) -> list[str]:
    text = normalise(message)
    return [name for name, pattern in READINGS if re.search(pattern, text)]


LDL_NOT_KNOWN = "It counts all the cholesterol in your blood together, so it does not show whether your LDL (\"bad\") cholesterol is high."


def _cholesterol_range(total: float) -> str:
    """Where a total falls in the ranges of the check-in form."""
    if total >= 240:
        return "That is well above normal (6.2 mmol/L or more)."
    return "That is above normal (5.2 to 6.1 mmol/L)." if total >= 200 else "That is in the normal range (under 5.2 mmol/L)."


def _my_lipid_part(records: Records, _page: dict[str, Any], message: str) -> str:
    """"Is my LDL high?": the check-in has one number for all cholesterol, which must not pass for LDL. A Tehran check-in has HDL too:
    it is read back without calling it good or bad, because no cut-off for it has been agreed."""
    latest = records.latest
    hdl = latest.get("hdl_cholesterol") if latest else None
    if hdl is not None and re.search(r"\bhdl\b|good cholesterol", normalise(message)):
        return _with_safety(records, (
            f"Your HDL cholesterol was {cholesterol_text(hdl)} in your check-in on {check_in_date(moment_of(latest))}. It is part of your estimate. What it means for you "
            "depends on your other results, so please go through it with your clinic."
        ))
    total = reading_text("cholesterol", latest) if latest else None
    saved = f" It has your total cholesterol: {total} on {check_in_date(moment_of(latest))}. That is not the same thing, and it can't tell you your LDL{'' if hdl is not None else ' or HDL'}." if latest and total else ""
    not_asked = "LDL or triglycerides" if hdl is not None else "LDL, HDL or triglycerides"
    return _with_safety(records, f"I don't have that number: the check-in does not ask for {not_asked}.{saved} A blood test called a lipid profile measures each of them, and a clinic can go through it with you.")


def _my_reading(records: Records, _page: dict[str, Any], message: str) -> str:
    latest = records.latest
    if latest is None:
        return "You don't have a saved check-in yet. Take the risk assessment to save your measurements."
    labels = {"bmi": "BMI", "blood_pressure": "blood pressure", "cholesterol": "total cholesterol", "glucose": "blood sugar", "weight": "weight", "height": "height"}
    targets = {
        "bmi": f"The Malaysian guideline's healthy goal is below {BMI_GOAL:g}.",
        "blood_pressure": f"The usual target is {bp_target_for(latest.get('diabetes_history')).label} mmHg; your doctor may set a different one.",
    }
    if latest.get("total_cholesterol"):
        targets["cholesterol"] = f"{_cholesterol_range(float(latest['total_cholesterol']))} {LDL_NOT_KNOWN}"
    elif reading_text("cholesterol", latest):
        targets["cholesterol"] = LDL_NOT_KNOWN
    date = check_in_date(moment_of(latest))
    lines = []
    for name in asked_readings(message):
        value = reading_text(name, latest)
        lines.append(f"Your {labels[name]} was {value} in your check-in on {date}. {targets.get(name, '')}".strip() if value else f"Your {labels[name]} was not entered in your check-in on {date}.")
    return _with_safety(records, f"{' '.join(lines)} This is the value saved then, not a new reading.")


# ---------- the plan ----------


def _no_plan(records: Records) -> str:
    if records.latest is None:
        return "You don't have an action plan yet. Take the risk assessment first, then open the Action Plan page and choose Create plan."
    older = " You have an earlier plan, but it was made for a different check-in." if records.has_older_plan else ""
    return f"You don't have an action plan for your latest check-in yet.{older} Open the Action Plan page and choose Create plan: it asks a few short questions first."


def ranked_actions(plan: dict[str, Any], limits: Limits) -> list[dict[str, Any]]:
    """Safety actions first, then the doctor's own, then by priority; the plan's order breaks ties. Exercise is left out while
    the patient's limits rule it out, also when the plan is older than the limit."""
    items = [item for item in plan.get("items") or [] if not (limits.exercise == "off" and item.get("pillar") == "exercise")]
    priority = {"high": 0, "medium": 1, "low": 2}

    def rank(item: dict[str, Any]) -> tuple[int, int, int]:
        key = item.get("factor_key")
        safety = SAFETY_FACTORS.index(key) if key in SAFETY_FACTORS else len(SAFETY_FACTORS)
        return safety, 0 if item.get("locked") else 1, priority.get(str(item.get("priority")), 1)

    return sorted(items, key=rank)


def goal_text(item: dict[str, Any]) -> str:
    """"10-minute walk after a meal, on Mon, Wed, Fri"."""
    goal = item.get("goal") or {}
    if not goal.get("target"):
        return ""
    days = goal.get("suggested_days") or []
    sessions = goal.get("sessions_per_week") or 1
    if len(days) == 7:
        when = ", every day"
    elif days:
        when = f", on {', '.join(day[:3].capitalize() for day in days)}"
    else:
        when = f", {sessions} days a week" if sessions > 1 else ""
    return f"{goal['target']}{when}"


def _action(records: Records, message: str) -> dict[str, Any] | None:
    """The action the question names ("the salt action"), or the one to start with."""
    ranked = ranked_actions(records.plan or {}, records.limits)
    words = set(re.findall(r"[a-z]{4,}", normalise(message))) - {"action", "actions", "first", "next", "start", "which", "what", "come", "comes", "should", "smaller", "simpler", "version", "sample", "ideas", "idea", "doctor", "today", "have", "option", "plan", "this", "that", "give", "example", "examples", "make", "easier", "more", "some", "step", "goal", "task", "please", "with", "feel", "hard"}
    named = [item for item in ranked if words & set(re.findall(r"[a-z]{4,}", f"{item.get('title')} {item.get('factor')}".lower()))]
    return (named or ranked or [None])[0]


def _with_action(reply: Any) -> Any:
    """Shared start of the plan answers: a very high reading, then "no plan", come before anything about an action."""
    def build(records: Records, page_context: dict[str, Any], message: str) -> str:
        if records.limits.urgent:
            return safety_text(records.limits) or ""
        if records.plan is None:
            return _no_plan(records)
        item = _action(records, message)
        if item is None:
            return _with_safety(records, "There is no action in your plan to start right now.")
        return _with_safety(records, reply(item))

    return build


def _by_doctor(item: dict[str, Any]) -> str:
    return " Your doctor added this one." if item.get("source") == "doctor" else ""


@_with_action
def _first_action(item: dict[str, Any]) -> str:
    parts = [f"Start with **{item['title']}** in your action plan.{_by_doctor(item)}"]
    if item.get("next_step"):
        parts.append(f"How to start: {item['next_step']}")
    if goal_text(item):
        parts.append(f"Goal: {goal_text(item)}.")
    return "\n\n".join(parts)


@_with_action
def _action_why(item: dict[str, Any]) -> str:
    return f"**{item['title']}**: {item.get('reason') or 'this is one of the saved actions in your plan.'}{_by_doctor(item)}"


@_with_action
def _action_examples(item: dict[str, Any]) -> str:
    examples = [str(example) for example in item.get("specific_examples") or [] if str(example).strip()]
    if not examples:
        return f"Your plan has no examples saved for **{item['title']}**. {('How to start: ' + item['next_step']) if item.get('next_step') else ''}".strip()
    return f"For **{item['title']}**, your plan suggests:\n\n" + "\n".join(f"- {example}" for example in examples)


@_with_action
def _action_easier(item: dict[str, Any]) -> str:
    tip = item.get("barrier_plan") or item.get("next_step")
    swap = "" if item.get("locked") or item.get("factor_key") in SAFETY_FACTORS else " You can also swap this action for another one on the Action Plan page."
    return f"For **{item['title']}**: {tip or 'start with the smallest version you can keep up.'}{swap}"


def _plan(records: Records, _page: dict[str, Any], _message: str) -> str:
    limits = records.limits
    if limits.urgent:
        return safety_text(limits) or ""
    if records.plan is None:
        return _no_plan(records)
    items = ranked_actions(records.plan, limits)
    lines = "\n".join(f"- **{item['title']}**{f': {goal_text(item)}' if goal_text(item) else ''}{' (from your doctor)' if item.get('source') == 'doctor' else ''}" for item in items)
    return _with_safety(records, f"Your action plan has {len(items)} {'action' if len(items) == 1 else 'actions'}, most important first:\n\n{lines}\n\n{_review_line(records.plan)}")


def plan_reasons(records: Records) -> str:
    """The plan with the saved reason for each action: what "why these?" gets when the AI can't answer."""
    items = ranked_actions(records.plan or {}, records.limits)
    lines = "\n".join(f"- **{item['title']}**: {item.get('reason') or 'one of your saved actions.'}{_by_doctor(item)}" for item in items)
    return _with_safety(records, f"Why each action is in your plan, most important first:\n\n{lines}")


def _review_line(plan: dict[str, Any]) -> str:
    review = plan.get("review") or {}
    if review.get("status") == "please_book_visit":
        return "Your doctor has looked at this plan and would like to see you. You can book a visit on the Appointments page."
    if review.get("status") not in (None, "not_reviewed"):
        date = check_in_date(review.get("reviewed_at"))
        changed = " You have changed it since then." if review.get("modified_since_review") else ""
        return f"{review.get('reviewed_by') or 'Your doctor'} reviewed it{f' on {date}' if date else ''}.{changed}"
    if review.get("requested_at"):
        return "It is waiting for your doctor's review."
    return "A doctor has not reviewed it yet."


def _progress(records: Records, _page: dict[str, Any], _message: str) -> str:
    if records.plan is None:
        return _no_plan(records)
    return "I can't see your progress here. What you log with \"Log today\" or \"Mark completed\" is kept only in the browser you use, so please check it on the Action Plan page."


def _doctor(records: Records, _page: dict[str, Any], _message: str) -> str:
    """The doctor's notes and own actions, word for word."""
    directive, _ = records_module._read("doctor's instructions", lambda: records_module.action_plan_directives.load_directive(records.user_id))
    plan = records.plan
    lines = []
    if plan is not None:
        note = (plan.get("review") or {}).get("note_to_patient")
        if note:
            lines.append(f"Review note: \"{note}\"")
        lines += [f"Action from your doctor: **{item['title']}**{f' ({goal_text(item)})' if goal_text(item) else ''}" for item in plan.get("items") or [] if item.get("source") == "doctor"]
    if directive is not None:
        if directive.doctor_note:
            lines.append(f"Ongoing advice: \"{directive.doctor_note}\"")
        if directive.foods_to_avoid:
            lines.append(f"Foods to avoid: {', '.join(directive.foods_to_avoid)}")
        if directive.max_minutes or directive.max_sessions:
            caps = [f"{directive.max_minutes} minutes a session" if directive.max_minutes else "", f"{directive.max_sessions} days a week" if directive.max_sessions else ""]
            lines.append(f"Exercise limit: up to {' and '.join(cap for cap in caps if cap)}")
        if directive.follow_up_timing:
            lines.append(f"Your doctor asked to see you {directive.follow_up_timing}")
    status = _review_line(plan) if plan is not None else _no_plan(records)
    if not lines:
        return _with_safety(records, f"There are no saved notes or instructions from your doctor. {status}")
    listed = "\n".join(f"- {line}" for line in lines)
    return _with_safety(records, f"Here is what your doctor has saved for you:\n\n{listed}\n\n{status}")


def _exercise(records: Records, _page: dict[str, Any], _message: str) -> str | None:
    text = safety_text(records.limits)
    if text and records.limits.exercise == "light" and records.limits.reason != "doctor_instruction":
        return f"{text} Light activity means an easy pace where you can still talk comfortably."
    return text


def _today(records: Records, _page: dict[str, Any], _message: str) -> str:
    """Actions planned for this weekday, one-off actions, and today's reminders and visits, on the patient's own calendar."""
    limits = records.limits
    if limits.urgent:
        return safety_text(limits) or ""
    now = patient_now()
    sections = []
    if records.plan is not None:
        planned, anytime = [], []
        for item in ranked_actions(records.plan, limits):
            goal = item.get("goal") or {}
            days = goal.get("suggested_days") or []
            line = f"- **{item['title']}**{f': {goal['target']}' if goal.get('target') else ''}"
            if DAYS[now.weekday()] in days:
                planned.append(line)
            elif not days:
                anytime.append(line)
        if planned:
            sections.append("Planned for today:\n" + "\n".join(planned))
        if anytime:
            sections.append("Not tied to a day, if you haven't done it yet:\n" + "\n".join(anytime))
        if not planned and not anytime:
            sections.append("Your action plan has nothing set for today.")
    else:
        sections.append(_no_plan(records))
    try:
        due = sorted(((moment, item) for item in _scheduled(records) if (moment := records_module.reminder_moments_today(item, now))), key=lambda pair: pair[0])
        if due:
            sections.append("Reminders today:\n" + "\n".join(f"- {_clock(moment)}: {item['title']}" for moment, item in due))
    except Unavailable:
        sections.append("I couldn't load your reminders, so check the Reminders page too.")
    try:
        visits = [moment for item in records.upcoming_appointments if (moment := to_patient_time(item["starts_at"])) and moment.date() == now.date()]
        if visits:
            sections.append(f"You have an appointment today at {_clock(visits[0])}.")
    except Unavailable:
        sections.append("I couldn't load your appointments, so check the Appointments page too.")
    return _with_safety(records, f"Today is {now:%A}, {now.day} {now:%B}.\n\n" + "\n\n".join(sections))


# ---------- reminders and appointments ----------


def _scheduled(records: Records) -> list[dict[str, Any]]:
    return [item for item in records.reminders if item.get("status") == "scheduled"]


def _reminders(records: Records, _page: dict[str, Any], _message: str) -> str:
    scheduled = _scheduled(records)
    if not scheduled:
        return "You have no active reminders. You can add one on the Reminders page."
    now = patient_now()
    coming = sorted(((moment, item) for item in scheduled if (moment := records_module.next_time(item, now))), key=lambda pair: pair[0])
    overdue = [item for item in scheduled if records_module.next_time(item, now) is None]
    lines = [f"- {_day(moment, now)} at {_clock(moment)}: {item['title']}{_repeats(item)}" for moment, item in coming[:5]]
    reply = f"You have {len(scheduled)} active {'reminder' if len(scheduled) == 1 else 'reminders'}."
    if lines:
        reply += f" Next{' five' if len(coming) > 5 else ''}:\n\n" + "\n".join(lines)
    if overdue:
        reply += "\n\nPast its time and not marked complete: " + "; ".join(str(item["title"]) for item in overdue[:3]) + "."
    return reply


def _repeats(item: dict[str, Any]) -> str:
    repeat = item.get("repeat_interval") or "once"
    return "" if repeat in ("once", "none") else ", repeats"


def _appointment(records: Records, _page: dict[str, Any], _message: str) -> str:
    upcoming = records.upcoming_appointments
    if not upcoming:
        return "You have no upcoming appointments. You can book one on the Appointments page."
    now = patient_now()
    first = to_patient_time(upcoming[0]["starts_at"])
    doctor = records.doctor_name(upcoming[0]["doctor_id"])
    who = "your doctor" if doctor == "Your doctor" else doctor
    more = f" You have {len(upcoming) - 1} more after that." if len(upcoming) > 1 else ""
    return f"Your next appointment is with {who}: {_day(first, now)} at {_clock(first)}.{more} You can change or cancel it on the Appointments page."


def _my_doctor(records: Records, _page: dict[str, Any], _message: str) -> str:
    if records.doctor is None:
        return "You don't have a doctor in this app yet. You choose one when you book your first appointment."
    return f"Your doctor in this app is {records.doctor}." if records.doctor != "Your doctor" else "You have a doctor in this app, but their name isn't saved."


# ---------- shared ----------


def _with_safety(records: Records, reply: str) -> str:
    """Very high blood pressure comes before any other answer about the patient's health."""
    limits = records.limits
    text = safety_text(limits) if limits.urgent or limits.reason == "very_high_blood_pressure" else None
    return f"{text}\n\n{reply}" if text else reply


def _clock(moment: datetime | None) -> str:
    return f"{moment.hour % 12 or 12}:{moment:%M} {'AM' if moment.hour < 12 else 'PM'}" if moment else ""


def _day(moment: datetime, now: datetime) -> str:
    if moment.date() == now.date():
        return "Today"
    if moment.date() == (now + timedelta(days=1)).date():
        return "Tomorrow"
    year = "" if moment.year == now.year else f" {moment.year}"
    return f"{moment:%A}, {moment.day} {moment:%B}{year}"


_ANSWERS = {
    "latest_risk": _latest_risk, "risk_change": _risk_change, "why_risk": _why_risk, "missing": _missing, "my_reading": _my_reading, "my_lipid_part": _my_lipid_part,
    "first_action": _first_action, "action_why": _action_why, "action_examples": _action_examples, "action_easier": _action_easier, "plan": _plan,
    "today": _today, "progress": _progress, "doctor": _doctor, "exercise": _exercise,
    "reminders": _reminders, "appointment": _appointment, "my_doctor": _my_doctor,
}
