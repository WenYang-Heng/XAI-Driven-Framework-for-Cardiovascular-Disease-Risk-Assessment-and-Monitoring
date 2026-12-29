from typing import Any

from app.services import chatbot_lookups, patient_model
from app.services.chatbot_numbers import check_in_date


FOLLOW_UP_CONFIRMATIONS = {"yes", "yeah", "yep", "sure", "ok", "okay", "please", "go ahead", "more"}


# Nothing here refers to a score the patient doesn't have (or that can't be loaded).
NO_RESULT_QUESTIONS = [
    "How do I take the risk assessment?",
    "What does the risk assessment ask?",
    "What is a CVD risk score?",
    "Can I leave some values unknown?",
]


def guided_questions_for_context(page_context: dict[str, Any]) -> list[str]:
    page = page_context.get("page", "unknown")
    if page_context.get("assessment_status") in {"none", "unavailable"} and page in {"assessment_result", "dashboard", "unknown"}:
        questions = NO_RESULT_QUESTIONS
    elif page == "assessment_result":
        questions = [
            "What does my risk score mean?",
            "Why is my risk category this level?",
            "What should I focus on first?",
            *(["Why is my confidence level low or medium?"] if str(page_context.get("confidence_level")).lower() in {"low", "medium"} else []),
            *(["What does it mean if some inputs are missing?"] if page_context.get("missing_inputs") else []),
        ]
    elif page == "action_plan":
        questions = [
            "Which action should I start with?",
            "What should I do today?",
            "Why does my plan have these actions?",
            "How can I track my progress?",
        ]
    elif page == "reminders":
        questions = [
            "How do reminders work?",
            "How can I set a reminder for an action item?",
            "What reminders are due soon?",
            "Can I change or cancel a reminder?",
        ]
    elif page == "assessment_form":
        questions = [
            "What if I don't know my blood pressure?",
            "How should I choose my activity level?",
            "What does cholesterol category mean?",
            "Can I leave some values unknown?",
        ]
    elif page == "dashboard":
        questions = [
            "Summarize my latest result",
            "What should I do today?",
            "How do I create an action plan?",
            "What does my risk category mean?",
        ]
    else:
        questions = [
            "How do I use this app?",
            "What is a CVD risk score?",
            "How do action plans work?",
            "What can this chatbot help with?",
        ]

    return questions[:5]


# In place of a reply that said how the patient's own LDL is.
LDL_NOT_KNOWN_REPLY = (
    "Your check-in asks for total cholesterol only, so I can't say how your LDL (\"bad\") or HDL (\"good\") cholesterol is. A blood test at a clinic can measure them. "
    "I can explain what they are and how they affect your arteries, or go through the cholesterol result you have saved."
)


def ldl_not_known_reply() -> str:
    if not patient_model.uses_tehran():
        return LDL_NOT_KNOWN_REPLY
    return (
        "Your check-in asks for total and HDL cholesterol, not LDL (\"bad\") cholesterol, and I don't judge how your HDL is. Your clinic can go through "
        "your lipid test with you. I can explain what they are and how they affect your arteries, or read back the values you have saved."
    )


def no_result_reply(status: str) -> str:
    """A question about the patient's own result when there is none, or it can't be loaded."""
    if status == "unavailable":
        return "I can't load your saved results right now, so I can't talk about your score. Please try again in a few minutes."
    if patient_model.uses_tehran():
        return chatbot_lookups.NO_TEHRAN_CHECK_IN
    return (
        "You don't have a risk score yet. To get one, take the risk assessment: it asks about your age, blood pressure, "
        "cholesterol, smoking and weight, and you can choose 'Not sure' for values you don't know."
    )


def generate_fallback_reply(
    message: str,
    page_context: dict[str, Any],
    retrieved_knowledge: list[dict[str, Any]] | None = None,
) -> str:
    lowered = message.lower()
    risk_score = page_context.get("risk_score") or page_context.get("latest_risk_score")
    risk_category = page_context.get("risk_category") or page_context.get("latest_risk_category")

    if any(term in lowered for term in ["medicine", "medication", "drug", "prescription"]):
        return (
            "This app cannot advise you to start, stop, or change medication. "
            "Please speak with a healthcare professional about medication concerns."
        )

    if any(term in lowered for term in ["chest pain", "shortness of breath", "faint", "emergency"]):
        return (
            "If you have urgent symptoms such as chest pain, severe shortness of breath, fainting, or severe weakness, "
            "please call 999 now or go to the nearest emergency department."
        )

    if any(term in lowered for term in ["risk", "score", "category", "result"]):
        status = page_context.get("assessment_status")
        if status in {"none", "unavailable"}:
            return no_result_reply(status)
        if status == "past" and risk_score is not None and risk_category:
            date = page_context.get("assessment_date")
            return (
                f"You are looking at a past check-in{f' from {date}' if date else ''}. It gave an estimate of {risk_score}%, labelled "
                f"{risk_category}. Your latest check-in may be different, so use that one for decisions about today."
            )
        if risk_score is not None and risk_category:
            return (
                f"Your current risk result is an estimate of {risk_score}% and is labelled {risk_category}. "
                "It helps you understand your general risk level, but it is not a diagnosis or an exact medical prediction."
            )
        return (
            "Your risk score is an estimate based on the information you provided. It helps show whether your estimated CVD risk "
            "is low, moderate, or high, but it is not a diagnosis."
        )

    if any(term in lowered for term in ["missing", "unknown", "don't know", "dont know", "not sure"]):
        if patient_model.uses_tehran():
            return (
                "The assessment needs exact values, so please don't guess. A clinic or pharmacy can measure your blood pressure, and a blood test gives your "
                "total cholesterol, HDL cholesterol and fasting glucose. Come back when you have them; your earlier results stay saved."
            )
        return (
            "If you do not know a value such as blood pressure or cholesterol, you can choose 'I'm not sure'. "
            "The estimate may be less accurate, but you can still use the app and update the value later."
        )

    if any(term in lowered for term in ["action", "plan", "start", "do today", "next"]):
        return (
            "A good next step is to review your action plan and start with one small, realistic change, such as walking for "
            "10 minutes, choosing a fibre-rich food, or reducing salty sauces. If your result is high or unclear, discuss it "
            "with a healthcare professional."
        )

    if lowered.strip() in FOLLOW_UP_CONFIRMATIONS:
        top_factors = page_context.get("top_factors") if isinstance(page_context.get("top_factors"), list) else []
        factor_text = ", ".join(str(factor) for factor in top_factors[:3]) if top_factors else "your main risk factors"
        return (
            f"Here are practical tips for {factor_text}: start with a 10-minute walk on most days, choose more fibre-rich "
            "foods such as oats, beans, vegetables, or fruit, and track blood pressure if you have a monitor. Pick one small "
            "step first and repeat it consistently."
        )

    if any(term in lowered for term in ["reminder", "remind", "due", "schedule"]):
        return (
            "Reminders help you remember practical health actions from this app, such as a walk, a blood pressure check, "
            "or reviewing your action plan. You can create, complete, or delete reminders from the Reminders page."
        )

    known = knowledge_reply(retrieved_knowledge or [])
    if known:
        return known

    return (
        "I can help explain your risk result, assessment inputs, action plan, or how to use this page. "
        "I provide general guidance only, not a diagnosis or exact medical advice."
    )


def what_if_reply(turn: dict[str, Any], card: dict[str, Any] | None) -> str:
    """The app's own part of every what-if reply: all the numbers (only from the card), the reasons and the cautions."""
    parts: list[str] = []
    opening = ""
    status = turn.get("status")
    if card is not None:
        date = check_in_date(card.get("assessed_at"))
        tehran = card.get("method", "score_card") != "score_card"
        chance = "10-year chance of heart disease or a stroke" if tehran else "10-year chance of a heart attack or stroke"
        now = f"{card['baseline_label']} from your check-in on {date}" if date else f"{card['baseline_label']} now"
        if card.get("best_achievable_only"):
            parts.append(
                f"If every changeable factor on your score were below its cut-off, your estimated 10-year chance of a heart "
                f"attack or stroke would be about {card['scenario_label']}, compared with {now} ({card['change_text'].lower()})."
            )
        else:
            parts.append(
                f"With these changes, your estimated {chance} would be about "
                f"{card['scenario_label']}, compared with {now} ({card['change_text'].lower()})."
            )
        effects = [*(card.get("moved") or []), *(card.get("unchanged") or [])]
        if card.get("moved"):
            listed = "\n".join(f"- {line}" for line in effects)
            opening = f"{parts.pop()}\n\n**What moves your score**\n{listed}\n\n"
        else:
            parts += effects
        doctor = card.get("with_your_doctor") or []
        notes = card.get("notes") or []
        if card.get("best_achievable_only") and doctor:
            # with_your_doctor belongs to the best achievable estimate, not to a tried scenario.
            parts.append("Reaching this includes targets you would work on with your doctor.")
        elif "bp_with_doctor" in notes:
            parts.append("A bottom blood pressure number of 100 or more is lowered with your doctor.")
        if any(warning.get("severity") == "danger" for warning in card.get("warnings") or []):
            parts.append("Some numbers in this scenario are outside a safe range, so it is not a target to aim for.")
        parts.append("This is a model estimate, not a diagnosis." if tehran else "This is an estimate from a points-based score, not a diagnosis.")
    elif status == "unscored":
        parts.append(
            "This is not part of the estimate, so it doesn't change the number here, but it still helps your "
            "heart and can help you reach your blood pressure and weight goals. Tap a suggestion below to see changes that do affect your score."
        )
    elif status == "clarify":
        if not turn.get("explanations"):
            parts.append("I want to make sure I try the right change. Could you pick one of the options below?")
    elif status == "no_assessment":
        if not turn.get("explanations"):
            parts.append("Please take the risk assessment first, so I can try changes on your own estimate.")
    elif status == "unavailable":
        if "storage_unavailable" in (turn.get("notes") or []):
            parts.append("I can't load your saved results right now, so I can't try this change. Please try again in a few minutes.")
        else:
            parts.append("Your risk estimate can't be worked out right now. Please try again in a few minutes.")
    elif status == "no_change":
        notes = turn.get("notes") or []
        if "already_non_smoker" in notes:
            parts.append("You don't smoke, so there's nothing to change there. Keep it that way.")
        if "glucose_with_doctor" in notes:
            parts.append("With diagnosed diabetes, blood sugar is managed with your doctor rather than changed here.")
    parts += turn.get("explanations") or []
    if turn.get("salt_substitute"):
        parts.append("Salt substitutes are not recommended here; cutting down on salt and salty sauces is the safer way to lower blood pressure.")
    return opening + " ".join(parts) or "I can help you try changes to your risk factors. Pick one of the suggestions below."


NEXT_STEPS = {
    "smoking": "A good first step is to pick a quit date and ask a clinic or pharmacy about quitting support, such as mQuit.",
    "weight": "A good first step is one change you can keep up, such as a smaller portion of rice at dinner.",
    "blood_pressure": "A good first step is to write down your readings for a week and show them to your doctor.",
    "cholesterol": "A good first step is to swap one fried meal this week for a steamed or grilled one, and ask when your next cholesterol test is due.",
    "glucose": "A good first step is to swap one sugary drink a day for water, and ask your doctor when to test again.",
}


GREETING_REPLY = (
    "Hello! I can explain your risk result, try changes such as quitting smoking, and help with your action plan, reminders and "
    "heart-healthy habits. What would you like to know?"
)
THANKS_REPLY = "You're welcome. Ask me any time about your result, your plan or your heart health."
UNCLEAR_REPLY = "I'm not sure what you'd like more about. Could you ask it as a full question, or pick one of the suggestions below?"
WHICH_SCENARIO_REPLY = "I no longer have that scenario. Please ask the what-if again, for example \"What if I quit smoking?\", and I can go through it with you."
OTHER_QUESTION_LEFT = "I haven't answered your other question here. Please ask it on its own."
OTHER_QUESTION_OUT_OF_SCOPE = "I can't help with the other part of your message, because it isn't about your heart health or this app."


def next_steps(levers: list[str]) -> str:
    """One prepared step per change, for "how do I get there?" when the AI is unavailable."""
    steps = [NEXT_STEPS[lever] for lever in levers if lever in NEXT_STEPS]
    return "\n".join(f"- {step}" for step in steps) if len(steps) > 1 else "".join(steps)


def what_if_next_step(card: dict[str, Any]) -> str:
    """Shown under the numbers when the AI's explanation is missing or was refused. Nothing for an unsafe scenario."""
    if any(warning.get("severity") == "danger" for warning in card.get("warnings") or []):
        return ""
    changes = card.get("changes") or []
    first = next((change for change in changes if not change.get("worse")), changes[0] if changes else None)
    return NEXT_STEPS.get(first["lever"], "") if first else "Pick one change to start with; small steps you can keep up work best."


def out_of_scope_reply() -> str:
    return (
        "I can only help with your CVD risk assessment, action plan, reminders, and how to use this app. "
        "You can ask me about your risk score, action items, or what to do next."
    )


def knowledge_reply(retrieved_knowledge: list[dict[str, Any]]) -> str | None:
    # Guideline excerpts are clinician-facing text; only curated, patient-ready snippets are echoed verbatim.
    curated = [item for item in retrieved_knowledge if item.get("kind") != "guideline"]
    if not curated:
        return None

    primary = curated[0]
    topic = str(primary.get("topic") or "")
    content = str(primary.get("content") or "").strip()
    if not content:
        return None

    next_step = _topic_next_step(topic)
    if next_step:
        return f"{content} A practical next step is to {next_step}"
    return content


def _topic_next_step(topic: str) -> str:
    if topic == "cholesterol":
        return "choose one fibre-rich food today, such as oats, beans, vegetables, or fruit."
    if topic == "physical_activity":
        return "start with a short walk or a few movement breaks, then build up gradually."
    if topic == "blood_pressure":
        return "record your blood pressure if you know it, or choose 'not sure' and update it later."
    if topic == "diet":
        return "pick one lower-salt or higher-fibre food swap that feels realistic."
    if topic == "smoking":
        return "consider support for quitting and discuss options with a healthcare professional."
    if topic == "blood_sugar":
        return "add your blood sugar category if you know it, or follow up with testing if you are unsure."
    if topic == "sleep":
        return "keep a consistent sleep routine where possible."
    if topic == "heart_health_basics":
        return "pick one small habit to work on first instead of changing everything at once."
    return ""
