"""Does a first step move the right way on things a plan wants less of? (ACTION_PLAN_V2_ENABLED, Commit 6a.)

Limited items are cigarettes, alcohol, sweet, salty and fried food, and the dishes on the "instead_of" side of
data/malaysian_food_swaps.json. A step may name one only while cutting it down or giving it up:

- a substitution ("swap X for Y", "Y instead of X") must take up something that isn't limited and must not give up
  the healthier side ("swap plain water for teh tarik");
- anywhere else, a limiting word must govern the item itself ("skip the gym and have a cigarette" does not).

Deterministic and conservative: wording it can't place is a problem, so the patient keeps the saved step.
"""

import re
from functools import lru_cache

from app.services.action_plan_usefulness import swap_dish_names

_BASE = (r"cigarettes?|smok\w+|rokok|vap(?:e|es|ing)|alcohol\w*|beers?|wine|liquor|sweet(?! potato| corn)\w*|sugar\w*|syrup|"
         r"soft drinks?|kuih|(?<!stir-)fried|salt|salty|salted|santan|kicap|budu|belacan")
_NOT_LIMITED_DISHES = {"kopi", "every meal", "fried", "full sugar"}  # too general, or already in _BASE

_LIMITER = (r"less|fewer|lower|low|reduc\w+|cut|cutting|half|halve|smaller|skip|skipping|without|avoid\w*|no|not|zero|delay\w*|"
            r"wait\w*|quit\w*|stop\w*|put off|putting off|hold off|leave out|leaving out|limit\w*|taste|log|track|note|write down|"
            r"count|don't|never|kurang|tanpa|resist\w*|remove|throw away|trim")
_LIMITERS = re.compile(rf"\b(?:{_LIMITER})\b")
_GOVERNED_WORDS = 6
_BREAKS = re.compile(r"\b(for|with|to|then|have|having|enjoy|enjoying)\b")
# "Don't skip your cigarette": the limiting word itself is undone.
_UNDONE = re.compile(r"\b(?:don't|never|no need to|why not|stop|avoid|without)\s+(?:cut|cutting|skip|skipping|delay\w*|avoid\w*|reduc\w+|"
                     r"limit\w*|quit\w*|stop\w*|wait\w*|have|having)\b")
_AFTER = re.compile(r"^(?:[\s-]free\b|\s+to (?:delay|skip)\b|[\s-]+(?:cravings?|urges?|triggers?|kurang manis|kosong|tanpa gula)\b)")
# Out of reach: "keep cigarettes out of your work bag", "move your cigarette pack away".
_PUT = re.compile(r"\b(?:keep|put|move|leave|store|place)(?: (?:your|the|any))?\s*$")
_AWAY = re.compile(r"^(?: packs?)?(?: \w+)? (?:out of|away)\b")
# The moment of wanting one ("when you reach for a cigarette", "before lighting a cigarette") is fine to name only when
# the same sentence says to hold off.
_URGE = re.compile(
    r"\b(?:(?:when|whenever|if|each time) you (?:reach for|want|crave|feel like)(?: (?:a|your|the|another))?|"
    r"before (?:lighting|having)(?: (?:a|your|the))?|before)\s*$")
_HOLD_OFF = re.compile(r"\b(?:delay(?:ing)? (?:it|that|one)|wait \d+|put it (?:aside|down|away|back)|set it aside|skip it|leave it|timer for \d+ minutes)\b")
_ON_THE_SIDE = re.compile(r"^\s+on the side\b")
_SAUCES = ("kicap", "santan", "salt", "budu", "belacan")

_HEALTHIER = re.compile(
    r"\b(water|kosong|kurang manis|unsweetened|vegetables?|sayur|ulam|salad|fruits?|whole ?grains?|wholemeal|brown rice|oats|"
    r"steamed|grilled|tofu|tempeh|gum|walk\w*|less|lower|smaller|sugar-free|smoke-free|alcohol-free)\b")

_VERB = r"(?:swap|swapping|switch|switching|replace|replacing|exchange|trade|change|changing)"
_INSTEAD = r"(?:instead of|rather than|in place of)"
# Tried in order; the first match decides. Groups: `drop` is given up, `adopt` is taken up.
_SUBSTITUTIONS = tuple(re.compile(pattern) for pattern in (
    rf"^{_INSTEAD} (?P<drop>[^,]+),\s*(?P<adopt>.+)$",
    rf"^(?P<adopt>.+?),? {_INSTEAD} (?P<drop>.+)$",
    r"\b(?:choose|pick|order|prefer) (?P<adopt>.+?) over (?P<drop>.+)$",
    r"\bsubstitute (?P<adopt>.+?) for (?P<drop>.+)$",
    r"\bsubstitute (?P<drop>.+?) with (?P<adopt>.+)$",
    r"\bswap in (?P<adopt>.+)$",
    rf"\b{_VERB} to (?P<adopt>.+?) from (?P<drop>.+)$",
    rf"\b{_VERB} to (?P<adopt>.+)$",
    rf"\b{_VERB} (?:out |from )?(?P<drop>.+?) (?:for|with|to|by) (?P<adopt>.+)$",
    rf"\b{_VERB} (?:out )?(?P<drop>.+)$",
))
_CUE = re.compile(rf"\b(?:{_VERB}|{_INSTEAD}|instead|substitut\w+)\b")


@lru_cache(maxsize=1)
def _limited() -> re.Pattern[str]:
    dishes = sorted((re.escape(name) for name in swap_dish_names() if name not in _NOT_LIMITED_DISHES), key=len, reverse=True)
    return re.compile(rf"\b(?:{'|'.join(dishes)}|{_BASE})\b")


def _limits(before: str) -> bool:
    """The nearest limiting word reaches the item: at most a few words away, with nothing in between that turns the
    sentence ("delay lunch for a cigarette")."""
    found = list(_LIMITERS.finditer(before))
    if not found:
        return False
    between = before[found[-1].end():]
    return len(re.findall(r"[\w'’]+", between)) <= _GOVERNED_WORDS and not _BREAKS.search(between)


def _governed(text: str) -> bool:
    """Every limited item in `text` is being cut down, avoided or logged."""
    if _UNDONE.search(text) and _limited().search(text):
        return False
    holds_off = bool(_HOLD_OFF.search(text))
    carried = False  # "less salt and kicap": the limiting word also covers the next item in the list
    for piece in re.split(r",|\b(?:and|or|but|then)\b", text):
        ok = None
        for match in _limited().finditer(piece):
            before, after = piece[:match.start()], piece[match.end():]
            governs = _limits(before)
            ok = bool(
                governs
                or (_PUT.search(before) and _AWAY.match(after))
                or (holds_off and _URGE.search(before))
                or _AFTER.match(after)
                or (match[0] in _SAUCES and _ON_THE_SIDE.match(after))
                or (carried and not before.split())
            )
            if not ok:
                return False
            carried = True  # a compound such as "sweet kuih" shares the limiting word
            if governs:
                piece_rest = piece[match.end():]
                if not _limited().search(piece_rest):
                    break
        carried = bool(ok)
    return True


def _right_way(sentence: str) -> bool:
    for pattern in _SUBSTITUTIONS:
        match = pattern.search(sentence)
        if not match:
            continue
        found = match.groupdict()
        drop, adopt = found.get("drop") or "", found.get("adopt") or ""
        if _HEALTHIER.search(drop) and not _limited().search(drop):
            return False
        # What comes before the substitution ("have a cigarette, then swap ...") is checked like any other text.
        return _governed(sentence[:match.start()]) and (not adopt or _right_way(adopt))
    if _CUE.search(sentence) and _limited().search(sentence):
        return False  # a substitution whose direction can't be told
    return _governed(sentence)


def encourages_limited_item(step: str) -> bool:
    """True when the step may ask for more of something the plan limits, or its direction can't be established."""
    text = step.lower().replace("’", "'").replace("do not", "don't")
    return not all(_right_way(sentence.strip()) for sentence in re.split(r"[.;!?:]+", text) if sentence.strip())
