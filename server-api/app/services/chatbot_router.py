"""What kind of question a chat message is (stage 8, commit 5). Fixed rules, no AI, the same on every page.

What-ifs are read first (`chatbot_what_if`). Everything else gets one Route here: which kind of answer it needs, whether the
guideline search is worth an embedding request, and whether it points back at an earlier question ("why?", "is that safe?").
Only a question that points back is sent with earlier messages.
"""

import re
from dataclasses import dataclass

from app.services.chatbot_text import normalise


@dataclass(frozen=True)
class Route:
    # greeting | thanks | assessment | action_plan | reminder | appointment | app_help | education | follow_up | unclear
    # | out_of_scope | unknown (no rule matched: the AI answers or redirects)
    intent: str
    search: bool = False
    refers_back: bool = False


# ---------- small talk and follow-ups ----------

_END = r"[\s.!?,:)]*$"
_GREETING = re.compile(
    r"^(?:(?:hi+|hello+|hey+)[ ,!]+)?(?:hi+|hello+|hey+|helo|hai|good (?:morning|afternoon|evening|day)|salam|assalamualaikum|selamat (?:pagi|petang|malam|tengah ?hari))"
    rf"(?:[ ,]+(?:there|again|everyone|doc|doctor))?{_END}"
)
_THANKS = re.compile(
    r"^(?:(?:ok(?:ay)?|great|perfect|no|yes|alright|cool|nice|good)[ ,.!]*)?(?:(?:many |no )?thanks?(?: you)?(?: (?:so|very) much| a lot| for .{1,40})?|thx|tq|cheers|terima kasih|(?:i )?(?:really )?appreciate (?:it|that|this)|got it|noted|understood|i see|bye|goodbye)"
    rf"(?:[ ,.!]+(?:bye|goodbye|thanks|thank you|got it))?{_END}"
    rf"|^(?:great|perfect|cool|nice|no|nope|not now|alright|bye|goodbye){_END}"
)
_OK = re.compile(rf"^(?:ok(?:ay)?|k|alright){_END}")
_BARE_FOLLOW_UP = re.compile(
    r"^(?:(?:yes|yeah|yep|yup|sure|ok(?:ay)?|please|and|but|so|then|hmm+)[ ,.!]*)*"
    r"(?:yes|yeah|yep|yup|sure|please(?: do)?|and|so|do (?:it|that)|any(?:thing| others?| more)(?: else)?|go ahead|go on|continue|carry on|more|tell me more(?: about (?:it|that|this))?|(?:can|could) you (?:explain|elaborate|say more)(?: (?:more|that|this|it|further))?"
    r"|explain(?: (?:more|that|this|it))?|elaborate|why(?: (?:is (?:that|this|it)(?: so)?|not|so|that|this|did (?:it|that|my \w+ \w+|my \w+ \w+ \w+) (?:change|not change|go (?:up|down))))?|how(?: (?:come|so|exactly|often|long|much|many|do i do (?:it|that|this)))?|what else|and then|what next"
    r"|(?:(?:can|could) you )?(?:please )?(?:give|show)(?: me)? (?:an?|some|more|a few)? ?(?:other )?examples?|(?:for )?examples?|like what|such as|what do you mean(?: by (?:that|this|it))?|(?:which|what) one(?: first| should i (?:do|start with|choose)(?: first)?)?)"
    rf"{_END}"
)
WHY = re.compile(r"^\W*(?:(?:but|and|so|ok(?:ay)?)\W+)*(?:why\b|how come\b)")
WHICH_FIRST = re.compile(r"\bwhich (?:one|of (?:them|these|those|the two))\b.*\b(?:more|better|bigger|important|matters?|priority|tackle)\b|\bwhich (?:change|one)\b.*\b(?:start|first|begin|most|best)\b|\b(?:which|what) one first\b")
_GET_THERE = re.compile(r"\b(?:get|getting) there\b|\bmake (?:this|it|that) (?:easier|happen)\b|\b(?:do|reach|achieve|manage) (?:this|that|it)\b|\bis (?:this|that|it|this scenario) (?:realistic|safe|normal|ok|okay|possible|enough|good|bad)(?: for me)?[\s.!?]*$")
_POINTS_BACK = re.compile(r"\b(?:it|that|this|them|those|these|they)\b|^(?:and|but|then|also|so)\b|^(?:what|how) about\b")
_NOT_POINTING = re.compile(
    r"\bthis (?:app|chat\w*|website|page|platform|system|score|assessment|week|month|year|morning|evening)\b|\bis it (?:\w+ )?(?:to|if|for|true|when)\b|\bdoes it mean\b"
    r"|\b(?:arrange|cancel|change|do|use|avoid|control|manage|lower|reduce|treat|prevent) (?:it|them)\b"
)
# "I still don't get it", "in simpler words": explain the last answer again.
_SIMPLIFY = re.compile(
    r"\b(?:simpler|simply|simple(?:r)? (?:words?|terms?|english|language|way)|easier (?:words?|terms?|to understand)|plain (?:words?|english|language)|layman\w*|like i'm (?:a |an )?(?:\d+|five|ten|kid|child|beginner)|lost me|too (?:technical|complicated))\b"
    r"|\b(?:don't|do not|dont|didn't|did not|still not|can't) (?:really |quite |still )?(?:get|understand|follow)(?: (?:it|that|this|you|what you mean|what you said))?[\s.!?]*$|\bconfusing\b|^(?:sorry )?(?:i'm|i am) (?:still |a bit )?confused[\s.!?]*$"
)
SHORT_WORDS = 6

# ---------- outside the app ----------

_WRITING_TASK = re.compile(r"\b(?:write|debug|fix|compile|translate|compose)\b.*\b(?:code|script|programs?|essay|poem|song|story|function|javascript|python|java|sql|html|homework|letter|sentence)\b")
# Clearly something else. Short on purpose: an ordinary word such as "job" or "phone" is no reason to refuse a patient, and
# anything unrecognised is left to the AI, which is told to redirect unrelated questions.
_OFF_TOPIC = re.compile(
    r"\bwho (?:won|scored|is winning)\b|\b(?:football|soccer|badminton|tennis|basketball|cricket|election)\b.*\b(?:results?|scores?|match|teams?|league|news)\b"
    r"|\b(?:results?|scores?|news)\b.*\b(?:football|soccer|badminton|tennis|basketball|cricket|election|match)\b"
    r"|\b(?:python|javascript|coding|programming|source code|homework|weather|bitcoin|crypto\w*|stock market|share prices?|invest(?:ing|ment)?s?|prime minister|politicians?|horoscope|lyrics|netflix)\b"
    r"|\b(?:book|find|cheap)\b.*\b(?:flights?|hotels?)\b|\bplan my (?:holiday|trip|vacation|wedding)\b|\bquit my job\b|\btell me a (?:joke|story)\b|\bcapital of\b"
)

# ---------- topics ----------

# Enough on their own, whatever else the message mentions ("is football good for my heart?").
_HEART_TOPIC = re.compile(
    r"\b(?:heart|cardi\w*|cardiovascular|strokes?|blood pressure|bp|hypertens\w*|systolic|diastolic|cholesterol|ldl|hdl|triglycerides?|lipids?|blood sugar|glucose|diabet\w*|hba1c|bmi|overweight|obes\w*"
    r"|smok\w*|cigarettes?|vap(?:e|es|ing)|nicotine|salt|salty|sodium|exercis\w*|workouts?|physical activity|diets?|fibre|fiber|arter(?:y|ies)|atheroscl\w*|arrhythm\w*|aneurysms?|plaques?|clots?|blood vessels?|angina|palpitations?|pulse|statins?|darah tinggi|kolesterol|jantung|strok|kencing manis|merokok)\b"
)
_OTHER_TOPIC = re.compile(
    r"\b(?:weight|lose|quit|walk\w*|jog\w*|run|running|swim\w*|cycl\w*|gym|yoga|activ\w*|foods?|eat\w*|meals?|eggs?|vegetables?|fruits?|oats?|oil|fried|fats?|fatty|rice|nasi|mee|roti|santan|sambal|teh|kopi|coffee|caffeine|sugar\w*|sweets?|alcohol|beer|wine|drink\w*"
    r"|sleep\w*|stress\w*|medicines?|medications?|tablets?|pills?|symptoms?|dizz\w*|menopause|family history|health check\w*|supplements?|garlic|healthy|health|quitting|lungs?|keto|vegan|vegetarian|calories|protein|breakfast|lunch|dinner|supper|snacks?|fasting|puasa|water|juice|herbal|vitamins?|doctor|clinic|breath\w*|tired|ag(?:e|eing)|inherited|genetic\w*)\b"
)

# ---------- parts of the app ----------

_REMINDER = re.compile(r"\bremind(?:er|ers|ed|ing)?\b|\bnotif(?:y|ications?)\b|\balarms?\b|\balerts?\b|\bnudge\w*|\bkeep forgetting\b")
_APPOINTMENT = re.compile(
    r"\bappointments?\b|(?<!\ba )(?<!cook)\bbook(?:ing|ings|ed)?\b(?! about)|\breschedul\w*|\b(?:next|clinic|follow-?up) (?:visit|date|session)\b|\bdue (?:back )?(?:at|to) (?:the |my )?(?:clinic|doctor|hospital)\b|\b(?:when|how soon)\b.*\b(?:see|seeing|visit|meet)\b.*\b(?:doctor|dr|clinic)\b|\b(?:time ?)?slots?\b|\b(?:postpone|move|arrange|cancel|change|confirm|miss(?:ed)?) (?:my |the |a )?(?:\w+ )?(?:visit|session|consultation)\b"
    r"|\b(?:seeing|see|meeting|meet) (?:dr\b|doctor \w+)|\bwhen (?:am i|do i|is my) (?:see|seeing|meet|meeting|next)\b.*\b(?:doctor|dr|visit)\b"
    r"|\b(?:see|meet|visit) (?:the|a|my) doctor\b.*\b(?:next week|tomorrow|today|arrange|how do i|online)\b"
)
_ACTION_PLAN = re.compile(r"\baction (?:plans?|items?|steps?)\b|\b(?:my|this|the|new|care) plan\b(?! b\b)|\b(?:this|which|my|first|next) actions?\b|\bthe (?:\w+ ){0,2}actions?\b|\bmy (?:tasks?|goals?)\b|\bone of my actions\b|\btrack my progress\b|\bmy progress\b")
_APP = re.compile(
    r"\b(?:this|the|your) (?:app|website|chat\w*|platform|system)\b|\bcardioxai\b|\bcare navigator\b|\b(?:what|how) can you (?:do|help)\b|\bwho are you\b|\bare you (?:a|an|real|human)\b|\bmy data\b|\bprivacy\b"
    r"|\b(?:take|retake|redo|start|do) (?:the|a|an|another|my) (?:\w+ )?(?:assessment|check-?in)\b|\bassessment ask\b|\bvalues? unknown\b|\bunknown values?\b|\bmissing\b|\b(?:don't|do not|dont) (?:know|have) (?:my|the|a|an)\b"
    r"|\b(?:my|an|the) (?:account|password|profile|email address)\b|\blog ?(?:in|out)\b|\bsign (?:in|out|up)\b|\bmy (?:answers?|details|inputs?|entries)\b|\b(?:colou?rs?|buttons?|icons?|bars?|charts?|grid|page|screen)\b"
    r"|\byour (?:information|advice|answers?|sources?|data)\b|\b(?:which|what) (?:guidelines?|sources?|dataset|study)\b"
    r"|\bchoose my activity level\b|\bwhat (?:is|are|does) (?:a |an |the )?(?:cvd |heart )?risk (?:scores?|categor(?:y|ies)|levels?)\b"
)
# "What should I do first?": general advice for this patient's main factors.
_PRIORITY = re.compile(
    r"\bfocus on\b|\bwhat should i (?:do|change|monitor|start)\b|\bwhere (?:should|do|can) i (?:start|begin)\b|\bchanges? would help\b|\bnext step\b|\bpriorit\w+\b|\bmost important (?:thing|change|factor)\b"
    r"|\b(?:lower|reduce|improve|keep|bring down|cut) (?:my |the |down )*(?:\w+ )?risk\b|\bhealthy habits\b|\bwhich change\b|\b(?:one|single|main|first) thing\b.*\bi (?:\w+ ){0,2}(?:change|fix|do|tackle|work on)\b|\bi (?:change|fix|tackle) first\b"
)
_ASSESSMENT = re.compile(
    r"\brisk\b|\bscores?\b|\bestimates?\b|\bconfidence\b|\bmy (?:\w+ )?(?:results?|category|percentage|check-?ins?|assessment)\b|\b(?:latest|last|past|previous) (?:results?|check-?ins?|assessment)\b"
    r"|\bmy (?:number|figure|habits)\b|\bcheck-?ins\b|\b\d+ ?(?:percent|per cent)\b|\bcompare\b.*\b(?:results?|last|previous)\b"
    r"|\bam i (?:in the )?(?:low|moderate|high)\b|\b\d+(?:\.\d+)?%"
)


# Only words that point at something already said ("and the other one?").
_FILLER = set("a and another at back but do first for from go going it its last like me more much my next no of off on one ones or other others please so still that the them then these they this those to too up yes".split())


# "Is mine high?": the measurement comes from the question before.
_MINE = re.compile(r"^(?:and |so |but |ok(?:ay)? )?(?:(?:is|was|are) mine\b(?: \w+){0,3}|what(?:'s| is| was| about) mine)[\s?.!]*$")


def asks_about_mine(message: str) -> bool:
    return bool(_MINE.search(normalise(message)))


def is_small_talk(message: str) -> bool:
    text = normalise(message)
    return bool(_GREETING.search(text) or _THANKS.search(text) or _OK.search(text))


def asks_to_simplify(message: str) -> bool:
    """Asks for the last answer again in easier words. "Explain cholesterol simply" names its own subject, so it does not."""
    text = normalise(message)
    return bool(_SIMPLIFY.search(text)) and not any(topic.search(text) for topic in (_HEART_TOPIC, _ACTION_PLAN, _ASSESSMENT, _REMINDER, _APPOINTMENT, _APP))


def is_bare_follow_up(message: str) -> bool:
    """Means nothing without the question before it."""
    text = normalise(message)
    return bool(_BARE_FOLLOW_UP.search(text)) or asks_to_simplify(text) or bool(_MINE.search(text)) or (
        len(text.split()) <= SHORT_WORDS + 2
        and bool(_GET_THERE.search(text) or WHICH_FIRST.search(text)) and not (_HEART_TOPIC.search(text) or _ACTION_PLAN.search(text))
    )


def route(message: str, has_subject: bool = False, asked: bool = False) -> Route:
    """`has_subject`: there is an earlier question to point back at. `asked`: the last reply ended with a question, so "ok"
    accepts it."""
    text = normalise(message)
    if _GREETING.search(text):
        return Route("greeting")
    if _OK.search(text):
        return Route("follow_up", search=True, refers_back=True) if asked and has_subject else Route("thanks")
    if _THANKS.search(text):
        return Route("thanks")
    if _WRITING_TASK.search(text) or (_OFF_TOPIC.search(text) and not _HEART_TOPIC.search(text)):
        return Route("out_of_scope")
    if is_bare_follow_up(text) or not set(re.findall(r"[a-z']+", text)) - _FILLER:
        if has_subject:
            return Route("follow_up", search=True, refers_back=True)
        if WHICH_FIRST.search(text):
            return Route("assessment", search=True)
        if re.search(r"\beasier\b", text):
            return Route("action_plan", search=True)
        return Route("unclear")

    back = has_subject and bool(_POINTS_BACK.search(_NOT_POINTING.sub(" ", text)))
    if _REMINDER.search(text):
        return Route("reminder", refers_back=back)
    if _APPOINTMENT.search(text):
        return Route("appointment", refers_back=back)
    if _ACTION_PLAN.search(text):
        return Route("action_plan", search=True, refers_back=back)
    if _APP.search(text):
        return Route("app_help", refers_back=back)
    if _HEART_TOPIC.search(text):
        return Route("education", search=True, refers_back=back)
    if _PRIORITY.search(text):
        return Route("assessment", search=True, refers_back=back)
    if _ASSESSMENT.search(text):
        return Route("assessment", refers_back=back)
    if _OTHER_TOPIC.search(text):
        return Route("education", search=True, refers_back=back)
    if has_subject and (back or len(text.split()) <= SHORT_WORDS):
        return Route("follow_up", search=True, refers_back=True)
    return Route("unknown", search=True)


# ---------- a what-if and another question in one message ----------

_OPENER = r"(?:who|where|will|would|does|do|did|is|are|can|could|should|how|why|which|when|what(?! (?:if|happens|would|will|about)\b))"
_BREAK = re.compile(rf"(?<=[?.!])\s+|\s*,?\s+(?:and|but|also|then)\s+(?=(?:also )?(?:{_OPENER}|what if|if i|if my)\b)|\s*,\s+(?=(?:{_OPENER}|what if)\b)", re.IGNORECASE)
_QUESTION = re.compile(rf"^(?:also )?{_OPENER}\b", re.IGNORECASE)
_ABOUT_THE_RESULT = re.compile(r"\b(?:risk|score|estimate|chances?|number|result|percentage|odds)\b", re.IGNORECASE)
_SAME_QUESTION = re.compile(r"^(?:also )?(?:will|would|does|do|is|are|can|could|should) (?:it|that|this|these|they|those)\b", re.IGNORECASE)


def split_parts(message: str) -> list[str]:
    """The separate questions in a message: "What is my risk, and when is my next appointment?" has two."""
    parts = [part.strip() for part in _BREAK.split(message.strip()) if part and part.strip()]
    return parts if len(parts) > 1 and all(_QUESTION.search(part) for part in parts) else [message]


def split_questions(message: str) -> tuple[str, list[str]]:
    """("What if I quit smoking", ["will I gain weight?"]): the what-if, and the other questions asked with it. Questions about
    the result itself ("how much would my risk drop?") belong to the what-if."""
    rest, others = [], []
    for part in (piece.strip() for piece in _BREAK.split(message.strip()) if piece and piece.strip()):
        about_result = _ABOUT_THE_RESULT.search(part) and not re.search(r"\bwhy\b", part, re.IGNORECASE)
        other = _QUESTION.search(part) and not about_result and not _SAME_QUESTION.search(part) and len(part.split()) >= 3
        (others if other else rest).append(part)
    return " and ".join(rest), others
