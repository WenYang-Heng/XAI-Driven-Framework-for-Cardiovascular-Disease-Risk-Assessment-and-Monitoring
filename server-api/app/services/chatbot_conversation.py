"""Questions the AI should talk through, instead of the app printing a record.

"Show me my plan" gets the saved list at once. "Explain my plan", "why these?" and "that one is too hard" are a conversation: the AI
gets the saved facts, the last few messages and the page, and the list is only the backup. The doctor's own words, reminders,
appointments and answers that hold them never go to the AI.
"""

import re
from collections.abc import Callable
from typing import Any

from app.models import ChatbotHistoryMessage
from app.services import chatbot_lookups, chatbot_teaching
from app.services.chatbot_numbers import check_in_date
from app.services.chatbot_records import Records, Unavailable, factors_of, is_current_score, moment_of, tehran_of
from app.services.chatbot_router import asks_about_mine, is_bare_follow_up, normalise, split_parts
from app.services.chatbot_what_if_view import percent_label, whole

PLAN = {"plan", "first_action", "action_why", "action_easier", "action_examples"}
RISK = {"latest_risk", "why_risk", "risk_change"}

# Asks to see the record itself. Anything else about the plan or the result is talked through.
_SHOW = re.compile(
    r"^(?:please |can you |could you )*(?:show|list|see|view|open|display|read|check)\b|^(?:what|what's|whats)(?: is| are| was|'s)? (?:in )?my\b(?!.*\b(?:mean|for|based|driving|raising|causing)\b)"
    r"|^my [\w ]{1,30}\??$|^do i have\b|^what (?:goals|actions) (?:do i have|are in)\b|\blast time(?:'s)? results?\b"
)
_EXPLAINS = re.compile(r"\b(?:explain|why|mean\w*|understand|about|through|think|worr\w+|help)\b")


def topic_of(name: str | None) -> str | None:
    return "plan" if name in PLAN else "risk" if name in RISK else None


def talks(message: str, name: str) -> bool:
    text = normalise(message)
    shows = name == "risk_change" or bool(_SHOW.search(text))  # a comparison is exact: the app states it
    return topic_of(name) is not None and (bool(_EXPLAINS.search(text)) or not shows)


def asks_about_the_plan(message: str) -> bool:
    """"Why is the walk in my plan?": about the plan, though not in the words of a lookup."""
    text = normalise(message)
    return bool(re.search(r"\b(?:my|this) (?:action )?(?:plan|actions?)\b", text) and _EXPLAINS.search(text)) or bool(re.search(r"^which (?:of (?:my|these|the) )?actions? (?:help|is|are|would|matter)", text))


def asks_about_the_result(message: str) -> bool:
    """"Is my cholesterol raising my risk?": about their own result."""
    return bool(re.search(r"^(?:is|are|does|do|how (?:much )?(?:is|does|do)|what)\b.*\b(?:rais\w*|affect\w*|increas\w*|driv\w*|add\w*)\b.*\bmy (?:risk|estimate|score|result)\b", normalise(message)))


def recent_topic(recent: list[ChatbotHistoryMessage]) -> str | None:
    """"plan" or "risk" when one of the last three questions was about it: "that one is too hard" is still about the plan."""
    for item in [item for item in reversed(recent) if item.role == "user"][:3]:
        for part in split_parts(item.content):
            if topic := topic_of(chatbot_lookups.find(part)):
                return topic
    return None


# ---------- what the AI is told ----------


def facts(topic: str, name: str | None, records: Records, message: str, page: dict[str, Any]) -> dict[str, Any] | None:
    """The saved facts for the topic, or None when the app has to answer by itself (nothing saved, an old score, an outage)."""
    try:
        latest = records.latest
        if latest is None or not is_current_score(latest) or records.limits.urgent:
            return None
        if topic == "risk" and latest.get("risk_score") is None:
            return None  # no percentage: the app says why in fixed words
        return _risk_facts(name, records, latest, page) if topic == "risk" else _plan_facts(name, records, message)
    except Unavailable:
        return None


def _risk_facts(name: str | None, records: Records, latest: dict[str, Any], page: dict[str, Any]) -> dict[str, Any]:
    percentage = float(latest["risk_score"]) * 100
    known: dict[str, Any] = {
        "check_in": check_in_date(moment_of(latest)),
        "estimated_risk": f"{percent_label(percentage)} chance of {'coronary heart disease or a stroke' if tehran_of(latest) else 'a heart attack or stroke'} in the next 10 years",
        "in_people": f"about {whole(percentage)} in 100 people with similar answers",
        "group": "High, set by a rule and not by the percentage" if tehran_of(latest) and latest.get("risk_category") == "high" and percentage < 20 else chatbot_lookups.BANDS.get(str(latest.get("risk_category"))),
        "raising_it_biggest_first": _their_factors(latest),
        "not_raising_it": _other_factors(latest),
        "not_entered": list(latest.get("missing_inputs") or []),
        "note": "An estimate, not a diagnosis.",
    }
    if model := tehran_of(latest):
        known["compared_with"] = "a typical person of the same age and sex" + (f", whose estimate is {percent_label(float(model['typical_risk']) * 100)}" if model.get("typical_risk") is not None else "")
        known["not_part_of_the_estimate"] = "weight, activity, diet and alcohol"
        if explained := chatbot_lookups._explained(latest):
            known["about_their_category"] = explained
    if (opened := chatbot_lookups._opened_check_in(records, page)) and opened.get("risk_score") is not None:
        known["older_check_in_open_on_the_page"] = f"{percent_label(float(opened['risk_score']) * 100)} on {check_in_date(moment_of(opened))}; use the latest one for decisions about today"
    if name == "risk_change":
        known["compared_with_before"] = chatbot_lookups.answer("risk_change", records, {}, "")
    return known


def _plan_facts(name: str | None, records: Records, message: str) -> dict[str, Any] | None:
    if records.plan is None:
        return None
    ranked = chatbot_lookups.ranked_actions(records.plan, records.limits)
    items = [item for item in ranked if item.get("source") != "doctor"]
    focus = chatbot_lookups._action(records, message) if name in PLAN - {"plan"} else None
    if not items or (focus is not None and focus.get("source") == "doctor"):
        return None  # the doctor's own action is shown word for word, never rewritten
    review = records.plan.get("review") or {}
    known: dict[str, Any] = {
        "saved_actions_most_important_first": [_action_facts(item, records.latest or {}) for item in items],
        "doctor_review": "reviewed" if review.get("status") not in (None, "not_reviewed") else "requested, waiting" if review.get("requested_at") else "not reviewed yet",
        "raising_their_estimate_biggest_first": _their_factors(records.latest or {}),
    }
    if (score := (records.latest or {}).get("risk_score")) is not None:
        known["estimated_risk"] = percent_label(float(score) * 100)
    if told := _their_answers(records.plan):
        known["what_they_told_the_app"] = told
    if len(items) < len(ranked):
        known["actions_from_their_doctor"] = f"{len(ranked) - len(items)} more, shown on the Action Plan page only"
    if focus is not None:
        known["asking_about"] = focus["title"]
    return known


# The saved measurement behind a factor.
_MEASURED = {"weight": "bmi", "bmi": "bmi", "blood_pressure": "blood_pressure", "cholesterol": "cholesterol", "glucose": "glucose"}


def _their_factors(latest: dict[str, Any]) -> list[dict[str, Any]]:
    """What raises this patient's estimate, with their own value and what the score gives without it (already worked out)."""
    found = []
    for item in factors_of(latest):
        known: dict[str, Any] = {"factor": item["label"], "can_change": bool(item.get("changeable"))}
        if value := _value(str(item.get("key")), latest):
            known["their_value"] = value
        if item.get("changeable") and item.get("risk_if_changed") is not None and item.get("change_hint"):
            known["if_changed"] = f"{item['change_hint']}, the estimate would be about {whole(float(item['risk_if_changed']) * 100)}% instead of {percent_label(float(latest['risk_score']) * 100)}"
        found.append(known)
    return found


def _other_factors(latest: dict[str, Any]) -> list[str]:
    """What the score looked at that does not raise it: "Cholesterol: normal (under 5.2 mmol/L)", or "not entered"."""
    if model := tehran_of(latest):
        return [f"{item['label']}: {item['reading']}" for item in model.get("factors") or [] if not item.get("applies") and item.get("key") != "hdl"]
    explanation = latest.get("explanation")
    card = explanation.get("score_card") if isinstance(explanation, dict) else None
    others = [item for item in (card or {}).get("factors") or [] if not item.get("applies") and item.get("label")]
    return [f"{item['label']}: {_value(str(item.get('key')), latest) or ('not entered' if str(item.get('key')) in _MEASURED else 'no')}" for item in others]


def _value(key: str, latest: dict[str, Any]) -> str | None:
    name = _MEASURED.get(key)
    value = chatbot_lookups.reading_text(name, latest) if name else None
    if value and name == "cholesterol":
        return f"{value} ({chatbot_teaching.TOTAL_ONLY if latest.get('hdl_cholesterol') is None else chatbot_teaching.TOTAL_AND_HDL})"
    return f"BMI {value}" if value and name == "bmi" else value


def _their_answers(plan: dict[str, Any]) -> dict[str, Any]:
    """Time, barriers and readiness from the plan's questions. Never the health questions."""
    preferences = (plan.get("generation_metadata") or {}).get("preferences")
    preferences = preferences if isinstance(preferences, dict) else {}
    known = {"minutes_a_day": preferences.get("time_per_day"), "what_gets_in_the_way": preferences.get("main_barriers"), "readiness": preferences.get("readiness")}
    return {key: value for key, value in known.items() if value}


def _action_facts(item: dict[str, Any], latest: dict[str, Any]) -> dict[str, Any]:
    key = str(item.get("factor_key"))
    raising = next((factor["label"] for factor in factors_of(latest) if factor.get("key") == key), None)
    known = {
        "linked_to": f"{raising}, which raises their estimate" if raising else "general heart health: not something that raises their estimate now", "their_value": _value(key, latest),
        "title": item["title"], "goal": chatbot_lookups.goal_text(item), "helps_with": item.get("factor"), "why": item.get("reason"), "first_step": item.get("next_step"),
        "easier": item.get("barrier_plan"), "examples": [str(example) for example in item.get("specific_examples") or []][:3],
    }
    return {key: value for key, value in known.items() if value}


# ---------- the conversation so far ----------

_SHOWN = {
    "plan": "their saved action plan", "risk": "their saved result", "reminders": "their reminders", "appointment": "their appointments", "my_doctor": "who their doctor is",
    "doctor": "what their doctor wrote", "my_reading": "a saved measurement", "my_lipid_part": "which cholesterol values are saved", "today": "today's actions and reminders", "exercise": "their exercise limits",
}


def safe_history(recent: list[ChatbotHistoryMessage], is_safety: Callable[[str], bool]) -> list[ChatbotHistoryMessage]:
    """The last messages as the AI may see them. Replies the app wrote from records become a note of what was shown, what-if cards
    lose their numbers (they are about a scenario, not the patient), and a safety message keeps nothing but the fact of it."""
    found: list[ChatbotHistoryMessage] = []
    asked = ""
    # "why?" after a card is answered by the app, with the scenario's own values. True at the start: the card may be further back.
    after_card = True
    for item in recent:
        if item.role == "user":
            asked = item.content
            content = "(a message about their safety)" if is_safety(asked) else asked
        elif is_safety(asked):
            content = "(The app gave safety advice.)"
        elif item.what_if_card:
            content = "(The app showed a what-if estimate. Its numbers are not the patient's result.)"
            after_card = True
        elif after_card and is_bare_follow_up(asked):
            content = "(The app explained its last answer.)"
        else:
            content = _shown(asked, item.content)
            after_card = False
        found.append(item.model_copy(update={"content": content, "what_if_card": False}))
    return found


def _shown(asked: str, reply: str) -> str:
    if asks_about_mine(asked):
        return "(The app showed a saved measurement.)"
    names = [name for part in split_parts(asked) if (name := chatbot_lookups.find(part))]
    if not names:
        return reply if not re.search(r"\byour doctor (?:added|reviewed|asked)\b|\(from your doctor\)", reply, re.IGNORECASE) else "(The app showed what their doctor saved.)"
    if len(names) == 1 and talks(asked, names[0]) and not re.search(r"from your doctor|your doctor (?:added|asked)|reviewed it", reply, re.IGNORECASE):
        return reply
    return f"(The app showed {', '.join(dict.fromkeys(_SHOWN.get(topic_of(name) or name, 'a saved record') for name in names))}.)"


# ---------- checking the reply ----------

_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_ALWAYS_FINE = {"10", "100", "999"}  # "10-year", "in 100 people", the emergency number


def number_not_given(text: str, known: str) -> str | None:
    """The first number in the reply that is not in anything the AI was given. List numbering is ignored."""
    given = {f"{float(number):g}" for number in _NUMBER.findall(known)} | _ALWAYS_FINE
    given |= {str(100 - int(number)) for number in re.findall(r"\babout (\d{1,2}) in 100\b", known)}  # "93 in 100 do not"
    return next((number for number in _NUMBER.findall(re.sub(r"(?m)^\s*\d+[.)]\s", "", text)) if f"{float(number):g}" not in given), None)
