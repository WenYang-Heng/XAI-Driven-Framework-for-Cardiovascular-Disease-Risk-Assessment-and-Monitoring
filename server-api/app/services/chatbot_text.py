"""One way to read a chat message: lower case, plain apostrophes, common short forms, and typos in the words the chat depends on."""

import re
from difflib import get_close_matches
from functools import lru_cache

_SHORT = {
    "im": "i'm", "ive": "i've", "dont": "don't", "doesnt": "doesn't", "didnt": "didn't", "cant": "can't", "wont": "won't", "isnt": "isn't", "whats": "what's",
    "wats": "what's", "wat": "what", "hows": "how's", "ym": "my", "bt": "but", "abt": "about", "u": "you", "ur": "your", "pls": "please", "plz": "please", "gonna": "going to", "wanna": "want to",
}
# Long words only: a short word is too easily another real word.
_IMPORTANT = (
    "cholesterol", "cigarette", "cigarettes", "smoking", "pressure", "reminder", "reminders", "appointment", "appointments", "assessment", "estimate", "diastolic", "systolic",
    "exercise", "symptoms", "diabetes", "medicine", "medication", "tablets", "weight", "doctor", "glucose",
)


# Real words that look like one of those.
_REAL = {"meditation", "remainder", "remainders", "reassure", "measure", "reassessment"}


@lru_cache(maxsize=4096)
def _word(word: str) -> str:
    if word in _SHORT:
        return _SHORT[word]
    if len(word) < 6 or not word.isalpha() or word in _IMPORTANT or word in _REAL or word.endswith(("ed", "ing")):
        return word
    close = get_close_matches(word, _IMPORTANT, n=1, cutoff=0.87)
    return close[0] if close and close[0][0] == word[0] else word


def normalise(message: str) -> str:
    text = message.lower().replace("’", "'").replace("‘", "'")
    text = re.sub(r"(\d),(\d{3})\b", r"\1\2", text)
    text = re.sub(r"[a-z]+(?:'[a-z]+)?", lambda match: _word(match.group()), text)
    return re.sub(r"\s+", " ", text).strip()
