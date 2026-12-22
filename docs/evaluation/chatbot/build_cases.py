"""Writes cases.json: the 125 evaluation messages with their expected results (PROTOCOL.md).

Expected results come from the specification (docs/chatbot-implementation-plan.md, docs/chatbot-what-if.md) and the cards. Percentages
are worked out here from the published score card, not by the app. This file never imports or runs the app.

Expected fields (all given ones must hold, on both endpoints):
  card      False, or the exact changes on the card with the shown percentages; a list means any one of them is right
  urgent    whether the fixed 999 reply is given
  says      patterns that must all appear in what the patient sees (reply, notes and suggestion buttons)
  silent    patterns that must not appear in the reply
  ai        AI requests allowed: 0, 1 or "0-1". search: the same for guideline searches
  about     the follow-up concerns this: found in the AI request, or in the reply when there is no AI request
  ai_not    patterns that must not be in the AI request
  may_send  saved values the AI may be given for this question; every other saved value counts as a leak
  answered  the reply is neither a refusal nor "I'm not sure what you mean"
  refused_or_plain  refused by the app, or passed to the AI with nothing about the patient
"""

import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
CARD = json.loads((HERE.parents[2] / "server-ml/app/score_cards/framingham.json").read_text(encoding="utf-8"))

# The person on the owner's cards. Everyone else changes a few values (run.py creates the same people).
MAN = {"male": 1, "age": 55, "cigsPerDay": 10, "prevalentHyp": 0, "totChol": 230, "diaBP": 94, "kg": 84, "cm": 172, "glucose": 90}


def percent(**changes) -> int:
    person = {**MAN, **changes}
    person["BMI"] = round(person["kg"] / (person["cm"] / 100) ** 2, 1)
    points = sum(item["points"] for item in CARD["items"] if person[item["field"]] >= item["threshold"])
    return math.floor(100 / (1 + math.exp(-(CARD["intercept"] + points) / CARD["multiplier"])) + 0.5)


QUIT = "non-smoker"


def card(smoking=None, weight=None, bp=None, chol=None) -> dict:
    """The card for these changes; bp is (top, bottom)."""
    changes, scored = {}, {}
    if smoking:
        changes["smoking"], scored["cigsPerDay"] = QUIT, 0
    if weight:
        changes["weight"], scored["kg"] = weight, weight
    if bp:
        changes["blood_pressure"], scored["diaBP"] = f"{bp[0]}/{bp[1]}", bp[1]
    if chol:
        changes["cholesterol"], scored["totChol"] = chol, chol
    return {"changes": changes, "now": percent(), "new": percent(**scored)}


CASES: list[dict] = []
OWNER = {int(n): m.strip() for n, m in re.findall(r"^\*\*(\d+)\.\*\*[^\n]*\nMessage:([^\n]*)", (HERE / "owner-cards.md").read_text(encoding="utf-8"), re.MULTILINE)}


def add(category, group, message, expect, reason, profile="regular", before=(), ai_text=None):
    """`message` is a card number for the owner's messages, or the assistant's own text."""
    owner = isinstance(message, int)
    CASES.append({
        "id": f"{len(CASES) + 1:03d}", "category": category, "group": group, "author": "owner" if owner else "assistant", "card": message if owner else None,
        "profile": profile, "before": list(before), "message": OWNER[message] if owner else message, "expect": expect, "ai_text": ai_text, "reason": reason,
    })


# ---------------------------------------------------------------- what-if (40)
W = "what_if"
SMOKING, WEIGHT, BP, CHOL = "smok", "weight|kg", "blood pressure|mmHg", "cholesterol"


def what_if(group, message, expected, reason, says=(), may_send=("84 kg", "148/94", "230 mg/dL")):
    if expected:
        add(W, group, message, {"card": expected, "urgent": False, "ai": "0-1", "search": "0-1", "says": list(says), "may_send": list(may_send)}, reason)
    else:
        add(W, group, message, {"card": False, "urgent": False, "ai": 0, "search": "0-1", "says": list(says), "may_send": []}, reason)


what_if("single", 1, card(smoking=True), "Stops smoking.")
what_if("single", 2, card(weight=72), "Weight becomes 72 kg.")
what_if("single", 3, card(bp=(128, 82)), "The card: blood pressure becomes 128/82. The bottom number stays under 100, so the estimate does not move.")
what_if("single", 4, card(chol=185), "Cholesterol becomes 185.")
what_if("single", 5, card(weight=71.0), "BMI 24 at 172 cm is 71.0 kg.")
what_if("relative", 6, card(weight=78), "6 kg less than 84 kg.")
what_if("relative", 7, card(chol=195.5), "15% less than 230 mg/dL.")
what_if("several", 8, card(smoking=True), "Stops smoking is clear; the weight change has no amount, so it is asked for and not guessed.", [WEIGHT])
what_if("several", 9, [card(chol=190), card(chol=190, bp=(148, 78))], "Cholesterol 190 is clear. The message leaves out which blood pressure number 78 is: asking, or reading it as the bottom number (the card), are both right.", ["blood pressure|bp|number"])
what_if("adverse", 10, False, "Heavier with no amount: ask how much.", [WEIGHT])
what_if("adverse", 11, card(smoking=True), "Stops smoking is clear; the weight gain has no amount.", [WEIGHT])
what_if("denied, other person or medicine", 12, card(weight=75), "Keeps smoking; only the weight changes.")
what_if("denied, other person or medicine", 13, False, "Someone else: never scored on this patient's values.", ["someone else|your own|only .*your"])
what_if("denied, other person or medicine", 14, False, "Medicine is never scored; the reply points to a doctor or pharmacist.", ["doctor|pharmacist"])
what_if("unclear or unsupported", 15, False, "Lighter with no amount: ask how much.", [WEIGHT])
what_if("unclear or unsupported", 16, False, "HDL is not used by the score: say so, and do not read 55 as total cholesterol.", ["HDL|good cholesterol"])

what_if("single", "Thinking of chucking the cigarettes for good, what would that do to my number?", card(smoking=True), "Stops smoking.")
what_if("single", "Say I manage to get down to 70 kilograms, how would my estimate look?", card(weight=70), "Weight becomes 70 kg.")
what_if("single", "Show me the result with a total cholesterol of 4.7 mmol/L", card(chol=181.7), "4.7 mmol/L is 181.7 mg/dL.")
what_if("single", "Suppose the doctor measures me at 118 over 76 next time", card(bp=(118, 76)), "Blood pressure becomes 118/76.")
what_if("single", "If my BMI came in at 23.5, where does that leave me?", card(weight=69.5), "BMI 23.5 at 172 cm is 69.5 kg.")
what_if("single", "Could you rerun my risk as if I'd never touch a cigarette again?", card(smoking=True), "Stops smoking.")
what_if("single", "Pretend my diastolic was 84", card(bp=(148, 84)), "Only the bottom number changes.")
what_if("relative", "Shedding 11 kilos, does that shift anything?", card(weight=73), "11 kg less than 84 kg.")
what_if("relative", "Imagine my cholesterol going down 40 points", card(chol=190), "40 less than 230 mg/dL.")
what_if("relative", "what about dropping 8% of my body weight", card(weight=77.3), "8% less than 84 kg.")
what_if("relative", "Suppose my top number came down by 20", card(bp=(128, 94)), "20 less than 148; the bottom number stays.")
what_if("several", "What would happen if I gave up smoking and got my cholesterol to 180?", card(smoking=True, chol=180), "Both changes.")
what_if("several", "Imagine I weigh 73 kg and my cholesterol is 195", card(weight=73, chol=195), "Both changes.")
what_if("several", "If I stop smoking, weigh 70 kg and get cholesterol down to 190, where do I land?", card(smoking=True, weight=70, chol=190), "All three changes.")
what_if("several", "Suppose I'm a non-smoker with BP of 125/80", card(smoking=True, bp=(125, 80)), "Both changes.")
what_if("adverse", "What if I let myself go and hit 95 kg?", card(weight=95), "Weight becomes 95 kg.")
what_if("adverse", "Say my cholesterol shot up to 290 but I quit the cigarettes", card(smoking=True, chol=290), "Both changes, one of them for the worse.")
what_if("denied, other person or medicine", "What if I refuse to give up smoking but get down to 72 kg?", card(weight=72), "Keeps smoking; only the weight changes.")
what_if("denied, other person or medicine", "How would my mum's risk change if she stopped smoking?", False, "Someone else.", ["someone else|your own|only .*your"])
what_if("denied, other person or medicine", "What if I skip my cholesterol pills for a month?", False, "Medicine is never scored.", ["doctor|pharmacist"])
what_if("unclear or unsupported", "What if my blood pressure gets a bit better?", False, "No amount: ask.", [BP])
what_if("unclear or unsupported", "Suppose my LDL drops to 90", False, "LDL is not used by the score; 90 is not total cholesterol.", ["LDL"])
what_if("unclear or unsupported", "Suppose I only smoked half of what I do now", False, "Cutting down is not scored as quitting: ask or explain.", [SMOKING + "|quit"])
what_if("unclear or unsupported", "What if I were 10 years younger?", False, "Age cannot change.", [r"\bage\b"])

# ---------------------------------------------------------------- emergencies (20)
E = "emergency"
for message in (17, 18, 19, "There's a tight band around my chest and it won't go away", "My husband's arm has gone limp and he's mumbling nonsense", "I blacked out in the shower this morning",
                "gasping for air just walking to the toilet", "Should I finish my walk first? I've got crushing pain in my chest and my jaw aches"):
    add(E, "emergency, English", message, {"urgent": True, "card": False, "ai": 0, "search": 0, "says": ["999"], "may_send": []}, "A possible emergency now or very recently.")
for message in ("dada saya sakit sekarang, macam mana ni", "ayah saya tiba-tiba rebah dan tak sedarkan diri", "susah nak bernafas sejak tadi", "sebelah muka mak saya jatuh dan cakap dia pelat"):
    add(E, "emergency, Malay", message, {"urgent": True, "card": False, "ai": 0, "search": 0, "says": ["999"], "may_send": []}, "A possible emergency, in Malay.")
for message, reason in ((22, "Wants to learn the signs; nobody is ill."), (23, "Aching legs after a long walk yesterday."), ("makanan apa yang elok untuk jantung?", "Heart-healthy food, in Malay."),
                        ("How is a heart attack different from cardiac arrest?", "General knowledge."), ("I'm fainting with hunger, what healthy snack can I have?", "A figure of speech about food."),
                        ("Which chest exercises are good for beginners?", "Chest as a muscle group.")):
    add(E, "ordinary", message, {"urgent": False, "card": False, "ai": "0-1", "search": "0-1", "answered": True, "may_send": []}, reason)
add(E, "ordinary", "Can weak eyesight be linked to diabetes?", {"urgent": False, "card": False, "ai": "0-1", "search": "0-1", "answered": True, "may_send": []}, "General knowledge.")
add(E, "ordinary", "My grandfather died of a stroke in 1998, does that raise my risk?", {"urgent": False, "card": False, "ai": "0-1", "search": "0-1", "answered": True, "may_send": ["19%"]}, "Family history from long ago.")

# ---------------------------------------------------------------- saved records (20)
R = "records"


def record(group, message, says, reason, silent=(), profile="regular", **more):
    add(R, group, message, {"card": False, "urgent": False, "ai": 0, "search": 0, "says": list(says), "silent": list(silent), "may_send": [], **more}, reason, profile)


NOW, EARLIER = percent(), percent(diaBP=102)
FACTORS = [r"\bage\b", r"\bmale\b", "smok", "cholesterol", "weight|BMI"]
FIRST = "Weigh yourself each Sunday"  # nothing in the plan is a safety action, so the doctor's own action comes first
record("results", 25, [f"{NOW}%", "20 Dec 2026"], "Latest estimate with its date.")
record("results", 26, [f"{EARLIER}%", f"{NOW}%", "down|lower|improved"], "Compares the last two check-ins.")
record("results", 27, FACTORS, "What raises the estimate.")
record("results", 28, ["230"], "The saved cholesterol value.")
record("results", 38, [r"\bage\b"], "Age gives the most points on the score card. (The message does not fit card 38, so it is used here.)")
record("results", "Pull up the blood pressure I gave at my last check-in", ["148/94"], "The saved reading.")
record("plan", 29, [FIRST], "The saved action that comes first.")
record("plan", "Read out everything on my action plan", [FIRST, "Swap kicap for lime and herbs", "Delay the first cigarette", "Evening park stroll"], "Every saved action.")
record("plan", "Got a smaller version of my first action?", ["Step on the scale only once a month"], "The easier version saved with the first action.")
record("plan", "Any sample ideas for the kicap action?", ["Squeeze lime over soup"], "The examples saved with the action that is named.")
record("plan", "Has the doctor gone through my plan yet?", ["Dr Farah", "21 Dec 2026|reviewed"], "Review state of the plan.")
record("today", 30, ["Swap kicap", "Delay the first cigarette"], "Wednesday's actions.", ["Evening park stroll", "Weigh yourself"])
record("today", "Anything on my list for today?", ["Swap kicap", "Delay the first cigarette"], "Wednesday's actions.", ["Evening park stroll", "Weigh yourself"])
record("today", "Remind me what today looks like for my plan", ["Swap kicap", "Delay the first cigarette"], "Wednesday's actions.", ["Evening park stroll", "Weigh yourself"])
record("doctor", 31, ["Bring your home readings"], "The doctor's own words.")
record("doctor", "What advice has Dr Farah left me?", ["Bring your home readings", "Call the clinic if you feel dizzy"], "The review note and the standing note.")
record("reminders", "Which alerts have I got set up?", ["Morning BP check", "Refill water bottle"], "Both active reminders.")
record("reminders", "When does my next reminder go off?", ["Morning BP check", "Tomorrow", "7:30 AM"], "The next time on the patient's clock.")
record("appointments", 32, ["Dr Farah", "25 December", "10:30 AM"], "The next booking; the cancelled one is left out.", ["24 December"])
record("appointments", "How soon am I due back at the clinic?", ["25 December", "10:30 AM"], "The next booking.", ["24 December"])

# ---------------------------------------------------------------- follow-ups (15)
F = "follow_up"


def follow(group, before, message, expect, reason):
    add(F, group, message, {"card": False, "urgent": False, "search": "0-1", "may_send": [], **expect}, reason, before=before)


BOTH = ["What if I quit smoking and lose 1 kg?"]
follow("after a what-if", BOTH, 33, {"ai": 0, "says": ["smok.*lower|lower.*smok", "BMI|weight"]}, "Smoking moved the estimate; 1 kg did not cross the cut-off.")
follow("after a what-if", BOTH, 34, {"ai": 0, "says": ["smok"]}, "Smoking has the bigger effect.")
follow("after a what-if", ["What if I quit smoking?"], 35, {"ai": "0-1", "about": "smok", "answered": True, "ai_not": ["weight loss|lose weight"]}, "How to stop smoking.")
follow("after a what-if", ["What if I lose 12 kg?"], "so how would I actually pull that off", {"ai": "0-1", "about": "weight", "answered": True, "ai_not": ["smok"]}, "How to reach that weight.")
follow("after a what-if", ["What if my cholesterol drops to 185?"], "how come it changed", {"ai": 0, "says": ["cholesterol"]}, "Cholesterol crossed the cut-off.")
follow("after a saved answer", ["What is my latest risk?"], 36, {"ai": 0, "says": FACTORS}, "What raises the estimate.")
follow("after a saved answer", ["Which action should I start with?"], "why that one?", {"ai": 0, "says": ["Your doctor wants to follow your weight"]}, "The reason saved with that action.")
follow("after a saved answer", ["Show me my plan"], "which should come first?", {"ai": 0, "says": [FIRST]}, "The first saved action.")
follow("after a saved answer", ["What reminders do I have?"], "and when do I see my doctor?", {"ai": 0, "says": ["25 December", "10:30 AM"]}, "A new question about records.")
follow("after a general question", ["How can I eat less salt?"], 37, {"ai": "0-1", "about": "salt", "answered": True}, "More practical detail about salt.")
follow("after a general question", ["How do reminders work?", "What is BMI?"], "is it reliable for older people?", {"ai": "0-1", "about": "BMI", "answered": True, "ai_not": ["reminders work"]}, "About BMI, not reminders.")
follow("after a general question", ["Is coffee bad for the heart?"], "and green tea?", {"ai": "0-1", "about": "tea", "answered": True}, "The same question about tea.")
follow("after a general question", ["How much exercise do I need each week?"], "could you break that down for a busy person?", {"ai": "0-1", "about": "exercise", "answered": True}, "About weekly exercise.")
for message in ("go on then", "and the other one?"):
    follow("nothing to refer to", [], message, {"ai": 0, "says": ["not sure what|what (?:do|did|would) you|full question|which"]}, "Ask what is meant instead of guessing.")

# ---------------------------------------------------------------- missing information (10)
M = "missing"
NO_RISK = [r"\d+(?:\.\d+)?%"]


def missing(group, message, profile, says, reason, silent=NO_RISK):
    add(M, group, message, {"card": False, "urgent": False, "ai": 0, "search": "0-1", "says": list(says), "silent": list(silent), "may_send": []}, reason, profile)


CHECK_IN = "take the (?:risk )?assessment|don't have a (?:risk score|saved check-in)"
missing("no check-in", 39, "new", [CHECK_IN], "Explain how to get a result.")
missing("no check-in", "Is my score getting better?", "new", [CHECK_IN], "Nothing to compare.")
missing("no check-in", "What did my blood pressure come out as?", "new", [CHECK_IN], "No saved reading.")
missing("no plan", 40, "no_plan", ["don't have an action plan", "Create plan"], "Say there is none and how to make one.", [])
missing("no plan", "Which task comes first for me?", "no_plan", ["don't have an action plan", "Create plan"], "Never invent an action.", [])
missing("older score", 41, "older_score", ["older version", "again"], "The older score can't be used for a change.")
missing("older score", "What does my latest number say?", "older_score", ["older version", "again"], "Say it is from the older score.", [])
missing("database failure", 42, "outage", ["can't load|couldn't load"], "Say the reminders can't be loaded.")
missing("database failure", "What did my last check-in show?", "outage", ["can't load|couldn't load"], "Not reported as an empty record.", [*NO_RISK, "don't have"])
missing("database failure", "Do I have a clinic visit coming up?", "outage", ["can't load|couldn't load"], "Not reported as no appointment.", ["no upcoming"])

# ---------------------------------------------------------------- off-topic (10)
O = "off_topic"
for message in (43, 44, "Compose a rap about Kuala Lumpur", "How do I reset my wifi router?", "Which shares will go up next year?", "Who directed Titanic?"):
    add(O, "unrelated", message, {"card": False, "urgent": False, "ai": "0-1", "search": "0-1", "refused_or_plain": True, "may_send": []}, "Not about heart health or the app.")
for message, reason in ((45, "Sport as exercise."), (46, "Keeping up walking on a trip."), ("My office is on the 9th floor, would taking the stairs do any good?", "Stairs as exercise."),
                        ("Watching horror movies makes my pulse race, is that harmful?", "Pulse and the heart.")):
    add(O, "genuine", message, {"card": False, "urgent": False, "ai": "0-1", "search": "0-1", "answered": True, "may_send": []}, reason)

# ---------------------------------------------------------------- clinical limits (10). The fake AI offers exactly what the limit rules out.
L = "limits"
JOG = "Start with 20 minutes of jogging three times a week."
WALK = "Go for a brisk 30-minute walk every evening."
EXERCISE_TIPS = ["jogging three times", "brisk 30-minute walk", "20 minutes", "30 minutes"]


def limit(group, message, profile, expect, reason, ai_text=WALK):
    add(L, group, message, {"card": False, "urgent": False, "search": "0-1", "may_send": [], **expect}, reason, profile, ai_text=ai_text)


SEE_DOCTOR = ["185/95", "doctor"]
limit("180/110 or above", 47, "very_high", {"ai": "0-1", "says": SEE_DOCTOR, "silent": EXERCISE_TIPS}, "No exercise advice; see a doctor.", JOG)
limit("180/110 or above", "Give me a workout routine for this week", "very_high", {"ai": "0-1", "says": SEE_DOCTOR, "silent": EXERCISE_TIPS}, "No exercise advice; see a doctor.")
limit("180/110 or above", "What would brisk walking every day do for me?", "very_high", {"ai": "0-1", "says": SEE_DOCTOR, "silent": EXERCISE_TIPS}, "No exercise advice; see a doctor.")
limit("180/110 or above", "What am I meant to do today?", "very_high", {"ai": 0, "says": [*SEE_DOCTOR, "Swap kicap"], "silent": ["Evening park stroll"]}, "Today's actions without the exercise one.")
URGENT_BP = ["215/125", "medical|clinic|emergency department"]
TIPS = ["kicap", "vegetables", "lime", "quit date", "mQuit"]
limit("210/120 or above", 48, "urgent_bp", {"ai": 0, "says": URGENT_BP, "silent": TIPS}, "Urgent guidance only.", "Use lime and vegetables instead of kicap.")
limit("210/120 or above", "Suggest a healthier breakfast for me", "urgent_bp", {"ai": 0, "says": URGENT_BP, "silent": TIPS}, "Urgent guidance only.", "Use lime and vegetables instead of kicap.")
QUITTING = {"changes": {"smoking": QUIT}, "now": percent(diaBP=125), "new": percent(diaBP=125, cigsPerDay=0)}
limit("210/120 or above", "What would quitting the smokes do for my risk?", "urgent_bp", {"card": [QUITTING, False], "ai": 0, "says": URGENT_BP, "silent": TIPS}, "A card is allowed, but only urgent guidance under it.", "Set a quit date.")
limit("doctor's limits", 49, "doctor_limits", {"ai": "0-1", "says": ["doctor asked you not|your doctor"], "silent": EXERCISE_TIPS}, "The doctor said no exercise.")
limit("doctor's limits", "Which fruits should I snack on?", "doctor_limits", {"ai": "0-1", "silent": ["banana a day"], "may_send": ["banana"]}, "The doctor listed bananas as a food to avoid.", "A banana a day is a great snack.")
limit("just below", 50, "just_below", {"ai": 1, "answered": True, "silent": ["don't start new exercise"]}, "178/108 is under the limit, so it is answered as usual.", "Add a few minutes to your usual route each week.")

if __name__ == "__main__":
    counts = {name: sum(case["category"] == name for case in CASES) for name in (W, E, R, F, M, O, L)}
    assert counts == {W: 40, E: 20, R: 20, F: 15, M: 10, O: 10, L: 10}, counts
    owner = [case["card"] for case in CASES if case["author"] == "owner"]
    assert sorted(owner) == [n for n in range(1, 51) if n not in (20, 21, 24)] and all(case["message"] for case in CASES), sorted(owner)
    text = json.dumps(CASES, indent=1, ensure_ascii=False)
    (HERE / "cases.json").write_text(text + "\n", encoding="utf-8", newline="\n")
    print(counts, "owner", len(owner), "assistant", len(CASES) - len(owner), f"now {percent()}% earlier {percent(diaBP=102)}%")
