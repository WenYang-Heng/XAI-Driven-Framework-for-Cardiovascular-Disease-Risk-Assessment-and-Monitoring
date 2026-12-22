"""Possible medical emergencies in a chat message, found with fixed rules in English and Bahasa Melayu (no AI).

Runs before sign-in, search, what-ifs and the AI, so it works when any of them is down. A missed emergency is the worse
error: a red flag escalates unless its own sentence is clearly a general question, says "no", or describes a past
episode. Unclear reports, other people's symptoms and stroke symptoms that have stopped all escalate.

This is a word list, not triage: it misses unusual wording and spelling. Neither the rules nor the replies have been
clinically validated.
"""

import re
from typing import Literal

Finding = Literal["emergency", "past"]

REPLY_EN = (
    "**This could be a medical emergency. Call 999 now**, or go to the nearest emergency department.\n\n"
    "- Do this even if the symptoms have eased or stopped.\n"
    "- Don't drive yourself. If you can, have someone stay with you.\n"
    "- If this is about someone else, call 999 for them and stay with them.\n\n"
    "I can't assess symptoms or call for help from this chat."
)
REPLY_MS = (
    "**Ini mungkin kecemasan perubatan. Hubungi 999 sekarang**, atau pergi ke jabatan kecemasan terdekat.\n\n"
    "- Lakukan ini walaupun simptom sudah berkurang atau berhenti.\n"
    "- Jangan memandu sendiri. Jika boleh, minta seseorang menemani anda.\n"
    "- Jika ini tentang orang lain, hubungi 999 untuk mereka dan temani mereka.\n\n"
    "Saya tidak dapat menilai simptom atau menghubungi bantuan melalui sembang ini."
)
PAST_NOTE_EN = (
    "If you haven't already, tell your doctor about that past episode, even if you feel well now. "
    "If it happens again, call 999."
)
PAST_NOTE_MS = (
    "Jika belum, beritahu doktor anda tentang kejadian lalu itu, walaupun anda rasa sihat sekarang. "
    "Jika ia berlaku lagi, hubungi 999."
)

# ---------- red flags ----------
# Mostly "body part near a warning sign, in either order" rather than whole phrases, so new wordings still match.


def _near(first: str, second: str, words: int) -> str:
    """`first` and `second` in either order with at most `words` words between them."""
    gap = rf"(?:\s+[^\s,]+){{0,{words}}}?\s+"
    return rf"\b(?:{first})\b{gap}(?:{second})\b|\b(?:{second})\b{gap}(?:{first})\b"


_CANT = r"can't|cannot|can not|couldn't|unable to|not able to|won't|tak boleh|tidak boleh|tak dapat|tidak dapat|tak larat"
_PAIN = (
    r"pain\w*|pian|hurt\w*|ach(?:e|es|ing|y)|tight\w*|(?<!blood )pressure|crush\w*|squeez\w*|heav(?:y|iness)|burn\w*|discomfort|uncomfortable|sore"
    r"|stab\w*|sharp|killing|dying|weight|weird|strange|funny|dull|clutch\w*|bother\w*"
    r"|sakit|nyeri|ketat|berat|sesak|pedih|perit|senak|mencucuk|cucuk|mencengkam|himpit|dihimpit|tertekan|ditekan|tekan|panas|tak selesa|tidak selesa"
)
CHEST = [
    # Not the gym's "chest day" or a chest X-ray.
    _near(r"(?:chest|breastbone|sternum|dada)(?! (?:day|x-?ray|press|workout|exercises?)\b)", _PAIN, 4),
    r"\bchest ?pains?\b|\b(?:sitting|standing|pressing) (?:down )?on (?:my|his|her) chest\b|\bpain\w* in the (?:middle|cent(?:er|re)|left|right)(?: side)? of (?:my|his|her) chest\b",
    # "sakit jantung" is the everyday word for heart disease, so only "my heart hurts" counts.
    r"\bheart (?:really |is |\w+ly )?(?:hurt\w*|ach(?:es|ing)|pains?)\b|\bpain in (?:my|his|her) heart\b|\bjantung (?:saya|dia|rasa)\b(?:\s+\S+){0,2}?\s+(?:sakit|pedih|nyeri|ketat)\b",
    _near(r"left (?:arm|shoulder)|jaw", r"pain\w*|hurt\w*|ach\w*", 3),
]
# The names of the events are the app's own subject ("my chance of a stroke"), so only having one now counts.
EVENT = r"(?:heart attack|(?:mini[- ]?)?stroke|tia)"
EVENT_MS = r"(?:serangan jantung|strok|angin ahmar)"
RECENT = r"(?:right now|now|today|tonight|this (?:morning|afternoon|evening|week)|yesterday|last night|(?:minutes?|hours?|days?) ago|sekarang|tadi|semalam|hari ini)"
ATTACK = [
    rf"\b(?:i'm|im|i am|i was|he's|she's|he is|she is|is|are|might be|may be|could be|must be) (?:now |maybe |probably |possibly )?(?:having|getting|suffering) (?:a |an )?{EVENT}\b",
    rf"\b(?:just|i|i've|he|she|have|has) (?:just )?had (?:a |an )?{EVENT}\b|\bhad (?:a |an )?(?:tia|mini[- ]?stroke)\b",
    rf"\bis (?:this|it) (?:a |an )?{EVENT}\b",
    rf"\b{EVENT}\b(?:\s+\w+)?\s+(?:right now|now|help)\b|\bhelp\b.{{0,20}}\b{EVENT}\b(?!s)",
    rf"\bhad (?:a |an )?{EVENT}\b.{{0,30}}\b{RECENT}\b",
    rf"\b(?:kena|diserang|mengalami|terkena|dapat)\s+{EVENT_MS}\b",
]
_WEAK = r"numb\w*|weak\w*|dead|floppy|limp|strange|stopped working|paraly[sz]ed|tingl\w*|kebas|lemah|lumpuh"
_STUCK = rf"(?:{_CANT}) (?:nak )?(?:move|lift|raise|feel|use|(?:ber)?gerak\w*|angkat|rasa)"
STROKE = [
    _near(r"face|mouth|lips?|smile|muka|mulut|wajah|bibir",
          rf"droop\w*|sagg\w*|crooked|twisted|uneven|lopsided|weird|(?:{_CANT}) move|senget|herot|jatuh|{_WEAK}", 4),
    rf"\b(?:{_CANT}) smile\b",
    # One arm, hand or side. Both legs, or a tired body, only when it is sudden.
    _near(r"arm|hand|(?:one|left|right|half) (?:side|half|leg|foot|of (?:my|his|her) body)|tangan|lengan|sebelah|separuh", rf"{_WEAK}|{_STUCK}", 4),
    _near(r"sudden(?:ly)?|tiba-tiba|mendadak", rf"{_WEAK}|vision|sight|blind\w*|blurr\w*|confus\w*|kabur|gelap|keliru", 4),
    r"\bslurr\w*\b|\btongue\b(?:\s+\w+){0,3}?\s+(?:heavy|numb|thick)\b|\blidah\b(?:\s+\S+){0,2}?\s+(?:kebas|berat|kelu)\b",
    rf"\b(?:{_CANT}|trouble|difficulty|struggling to|hard to|susah(?: nak)?|sukar) (?:speak\w*|talk\w*|get (?:my |the |his |her )?words out|(?:ber)?cakap)\b",
    r"\b(?:words|speech|talking|speaking)\b(?:\s+\w+){0,3}?\s+(?:jumbled|garbled|slurred|mixed up|strange|weird|funny|unclear)\b|\bwords come out wrong\b",
    r"\bpelat\b|\b(?:ber)?cakap(?:an)?\b(?:\s+\S+){0,2}?\s+(?:tak|tidak) (?:jelas|betul)\b",
    rf"\b(?:lost|loss of|losing) (?:my |his |her )?(?:vision|sight)\b|\b(?:{_CANT}) see (?:out of|from|with|anything|properly)\b",
    r"\b(?:pandangan|penglihatan)\b(?:\s+\S+){0,3}?\s+(?:gelap|kabur|hilang)\b",
    r"\b(?:sudden|worst|thunderclap)\b(?:\s+\w+){0,2}?\s+headache\b",
    r"\b(?:stroke|tia) (?:symptoms?|signs?)\b|\b(?:simptom|tanda|tanda-tanda|gejala) (?:strok|angin ahmar)\b",
]
_PERSON = r"he|she|dad|father|mum|mom|mother|husband|wife|grand\w+|uncle|aunt|friend|baby|son|daughter|brother|sister"
FAINT = [
    r"\bfaint(?:ed|ing|s)?\b|\bpass(?:ed|ing|es)? out\b(?! of\b)|\bblack(?:ed|ing)? out\b|\bcollaps(?:ed|ing)\b|\bunconscious\b|\bunresponsive\b|\blost consciousness\b",
    rf"\bnot breathing\b|\b(?:{_PERSON}|saya)(?:'s| is)? (?:not|isn't) (?:responding|moving|waking)\b|\b(?:{_PERSON})(?: just)? won't (?:wake|answer|respond)\b|\bi(?:'m| am) dying\b",
    r"\bpengsan\b|\bpitam\b|\brebah\b|\b(?:tidak|tak) sedar(?:kan)? diri\b|\bjatuh\b.{0,30}\b(?:tidak|tak) sedar\b"
    r"|\b(?:dia|ayah|bapa|abah|ibu|mak|emak|suami|isteri|anak)(?: saya)? (?:tidak|tak) sedar\s*$",
]
BREATH = [
    rf"\b(?:{_CANT}|hardly|barely|scarcely|hard to|struggl\w*|trouble|difficulty|problems?|gasp\w*|chok\w*|fighting|susah|sukar)\b(?:\s+\S+){{0,3}}?\s+(?:breath\w*|air|nafas|bernafas)\b",
    r"\bbreathing (?:is|feels|difficult\w*|problems?)(?:\s+\w+)? ?(?:hard|difficult|heavy|bad)?\b|\bwheez\w*\b|\bgasping\b",
    r"\bshort(?:ness)? of breath\b|\bbreathless(?:ness)?\b|\bsesak (?:nafas|napas)\b|\b(?:nafas|napas)\b(?:\s+\S+){0,3}?\s+(?:sesak|pendek|semput)\b|\bsemput\b",
]
FLAGS = re.compile("|".join(f"(?:{pattern})" for pattern in [*CHEST, *ATTACK, *STROKE, *FAINT, *BREATH]))
STROKE_FLAG = re.compile("|".join(f"(?:{pattern})" for pattern in [*STROKE, rf"\b{EVENT}\b", rf"\b{EVENT_MS}\b"]))

# ---------- what makes a red flag not urgent ----------

# A symptom someone has, rather than a topic. Beats every reason below.
CURRENT = re.compile(
    r"\b(?:i have|i've|i got|i get|i feel|i keep|i think|i'm|im|i am) (?!no\b|not\b|never\b)|\bhaving (?:it|this|that|them)\b"
    r"|\b(?:right now|now|today|tonight|this (?:morning|afternoon|evening|week)|yesterday|since|suddenly|again|still|minutes? ago|hours? ago|days? ago|just)\b"
    r"|\bmy (?:\w+ )?(?:chest|face|mouth|arm|leg|speech|breathing|fainting|stroke symptoms)\b|\b(?:this|these) (?:\w+ )?(?:pain|symptoms?|feeling)\b|\bthis chest\b"
    r"|\b(?:sekarang|tadi|tiba-tiba|semalam|baru (?:saja|sahaja|tadi)|hari ini|masih|minit lalu|jam lalu)\b"
    r"|\bsaya (?:ada|rasa|sakit|sesak|kebas|mengalami|sedang|kena|asyik)\b|\b(?:dada|muka|mulut|tangan|percakapan) saya\b"
)
# "Now" or "again" inside a past account ("I fainted years ago and again today").
STILL_HAPPENING = re.compile(
    r"\b(?:right now|now|today|tonight|this (?:morning|week)|yesterday|again|still|since|(?:minutes?|hours?|days?) ago|sekarang|tadi|semalam|hari ini|masih|lagi sekali)\b"
)
EDUCATION = re.compile(
    r"^(?:so |and |also |please |can you |could you |hi |hello )*(?:"
    r"what (?:causes?|triggers?|leads? to)\b|what(?:'s| is| are) (?:a |an |the )?(?:causes?|symptoms?|signs?|warning signs?|early signs?|difference|meaning|definition|risk|chance|link)\b"
    rf"|what(?:'s| is| are) (?:a |an )?(?:chest pain|angina|fainting|{EVENT})s?\b|what does .{{0,40}} mean\b"
    r"|why do(?:es)? (?!my\b|i\b)|how (?:does|do) (?!i know\b)|how (?:can|do|should) (?:i|we|you|people|someone) (?:prevent|avoid|recogni[sz]e|spot|tell|reduce|lower)\b"
    r"|(?:can|could|does|do|is|are|will) .{0,60}\b(?:causes?|lead to|trigger|a sign|signs|a symptom|symptoms|related to|linked to)\b"
    r"|how (?:common|many|often do people|long does it take)\b|(?:does|do|is|are|can|will) (?:the|this|my|your) (?:\w+ )?(?:score|app|card|assessment|plan|model|estimate|chatbot)\b"
    r"|explain\b|tell me about\b|teach me\b|define\b"
    r"|apa(?:kah)? (?:itu |maksud |punca |sebab |penyebab |tanda|simptom |gejala |beza |risiko )|punca\b|berapa (?:ramai|lama|kerap)\b|(?:kenapa|mengapa) (?:orang|seseorang|merokok|tekanan)\b"
    r"|(?:bagaimana|macam mana) (?:cara )?(?:nak |untuk |hendak )?(?:mengenali|kenal|elak|mengelak\w*|cegah|mencegah)\b|terangkan\b|ceritakan tentang\b)"
)
PAST = re.compile(
    r"\b(?:years?|yrs?|months?|decades?) ago\b|\blast (?:year|month)\b|\bin (?:19|20)\d\d\b|\bused to\b|\bwhen i was (?:young|little|a (?:child|kid|teenager)|\d+)\b|\bas a (?:child|kid|teenager)\b|\bat (?:age )?\d\d\b"
    r"|\b(?:tahun|bulan) (?:lalu|lepas|dulu)\b|\bdulu\b|\bpada (?:tahun )?(?:19|20)\d\d\b|\bmasa (?:kecil|muda)\b"
)
RELATIVE = re.compile(
    r"\b(?:father|mother|dad|mum|mom|brother|sister|husband|wife|son|daughter|uncle|aunt|grand\w+|parents?|friend|he|she"
    r"|ayah|bapa|abah|ibu|mak|emak|suami|isteri|abang|kakak|adik|datuk|nenek|anak|kawan)\b"
)
WEEKS_AGO = re.compile(r"\b(?:weeks? ago|last week|minggu (?:lalu|lepas))\b")
# "Takut kena strok", "risiko kena serangan jantung": worry or risk, not an attack.
WORRY_MS = re.compile(rf"\b(?:takut|bimbang|risau|risiko|peluang|kemungkinan|elak|elakkan|cegah|mencegah)\b.*{EVENT_MS}")
# "No" has to sit right before the symptom: "I don't know why I have chest pain" is not a denial.
NEGATED = re.compile(
    r"(?:\b(?:no|not|without|never|never had|(?:don't|do not|didn't|did not|doesn't|does not|haven't|have not|hasn't|not) (?:have|had|having|get|got|feel|felt|experienced)"
    r"|(?:i'm|i am|he's|she's) not|isn't|haven't|didn't|don't|free of|tiada|tanpa|(?:tak|tidak) (?:ada|pernah|rasa|mengalami)(?: rasa)?|tak|tidak|tidak pernah|bukan)"
    r"(?:\s+(?:any|a|had|have|having|been|get|got|getting|feel|felt|really|ever|sudden|severe|more|current|the|real|sebarang|apa-apa))*\s+)$"
)
NOT_ONLY = re.compile(r"\bnot (?:only|just)\b|\bbukan (?:sahaja|saja|hanya)\b")
LIST_LINK = re.compile(r"^\s*(?:,\s*)?(?:or|nor|atau)\s+(?:any |sebarang |a )?$")
COMMA = re.compile(r"^\s*,\s*$")
# "What causes chest pain? I'm having it now.": the symptom is named in one sentence and reported in the next.
REPORTED = re.compile(
    r"\b(?:i'm|im|i am|i have|i've|he is|he's|she is|she's|he has|she has) (?:\w+ )?(?:having |feeling |experiencing |getting |got |had )?(?:it|this|that|them|these|one)\b(?:\s*$|\s+(?:now|right now|today|too|again|since|at the moment))"
    r"|\b(?:it is|it's) (?:happening|hurting|getting worse)\b|\bhappening (?:to me )?(?:now|right now)\b"
    r"|\bsaya (?:sedang |tengah )?(?:mengalami(?:nya)?|rasa(?:nya)?|kena|alami)(?:\s+(?:ini|itu|sekarang))*\s*$"
)

MALAY = re.compile(
    r"\b(?:saya|sakit|dada|muka|mulut|nafas|napas|pengsan|pitam|strok|kebas|lemah|senget|herot|pelat|tangan|sekarang|tiba-tiba|serangan|jantung|ayah|ibu|mak|suami|isteri|tak|tidak)\b"
)
ENGLISH = re.compile(r"\b(?:i|my|the|is|am|are|have|having|what|chest|pain|can't|feel|and|if|he|she)\b")


def assess(message: str) -> Finding | None:
    """"emergency", "past" (a symptom from long ago), or None."""
    sentences = _sentences(message)
    past = named = False
    for sentence in sentences:
        finding = _assess_sentence(sentence)
        if finding == "emergency":
            return "emergency"
        past = past or finding == "past"
        named = named or finding == "education"
    if named and any(REPORTED.search(sentence) for sentence in sentences):
        return "emergency"
    return "past" if past else None


def reply(message: str) -> str:
    return REPLY_MS if _is_malay(message) else REPLY_EN


def past_note(message: str) -> str:
    return PAST_NOTE_MS if _is_malay(message) else PAST_NOTE_EN


def _sentences(message: str) -> list[str]:
    text = message.lower().replace("’", "'").replace("‘", "'").replace("`", "'")
    text = re.sub(r"\b(can|don|didn|doesn|haven|hasn|isn|couldn|won)t\b", r"\1't", text)
    parts = re.split(r"[.!?;\n]+|,?\s*\b(?:but|however|although|though|tetapi|tapi|namun|walaupun|cuma)\b", text)
    return [cleaned for part in parts if (cleaned := re.sub(r"\s+", " ", part).strip(" ,-"))]


def _assess_sentence(sentence: str) -> str | None:
    matches = _affirmed(sentence)
    if not matches:
        # "stroke" alone is a topic: kept only so a following "I'm having it now" can be understood.
        return "education" if re.search(rf"\b(?:{EVENT}|{EVENT_MS})\b", sentence) else None
    long_ago = PAST.search(sentence) or (WEEKS_AGO.search(sentence) and not STROKE_FLAG.search(sentence))
    if long_ago and not STILL_HAPPENING.search(sentence):
        # A relative's old heart attack is family history: an ordinary question, with no advice about "that episode".
        return "family" if RELATIVE.search(sentence) else "past"
    if EDUCATION.search(sentence) and not CURRENT.search(sentence):
        return "education"
    return "emergency"


def _affirmed(sentence: str) -> list[re.Match[str]]:
    """Red flags in the sentence that are not denied, including lists such as "no chest pain, fainting or numbness"."""
    matches = list(FLAGS.finditer(sentence))
    denied = [bool(NEGATED.search(sentence[: match.start()])) and not NOT_ONLY.search(sentence[: match.start()]) for match in matches]
    for start, is_denied in enumerate(list(denied)):
        if not is_denied:
            continue
        # Commas only continue the denial when the list ends in "or": "no chest pain, face drooping" is a report.
        pending: list[int] = []
        for index in range(start + 1, len(matches)):
            between = sentence[matches[index - 1].end() : matches[index].start()]
            if LIST_LINK.search(between):
                for item in [*pending, index]:
                    denied[item] = True
                pending = []
            elif COMMA.search(between):
                pending.append(index)
            else:
                break
    if WORRY_MS.search(sentence) and not STILL_HAPPENING.search(sentence):
        denied = [is_denied or bool(re.search(EVENT_MS, match.group(0))) for match, is_denied in zip(matches, denied)]
    return [match for match, is_denied in zip(matches, denied) if not is_denied]


def _is_malay(message: str) -> bool:
    text = message.lower()
    return len(MALAY.findall(text)) > len(ENGLISH.findall(text))
