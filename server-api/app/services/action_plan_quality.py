"""Server-side safety and quality checks for AI-written action items.

The prompt already forbids medication advice, diagnoses and invented figures; these checks verify the
output instead of trusting it. They are deterministic and conservative:

- Leaked excerpt refs such as "(G1)" are removed automatically ("fixed").
- Medication or supplement names, doses, diagnosis wording, and clinical figures (mmHg, mg/dL, kg, drinks,
  grams of salt...) that do not appear in the guideline excerpts or the user's own inputs make the item
  "rejected"; the caller then asks the AI for a corrected version or falls back to a vetted template.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

TEXT_FIELDS = ("title", "reason", "timeframe", "next_step", "barrier_plan", "measure", "target")
LIST_FIELDS = ("specific_examples",)

REF_PATTERN = re.compile(r"\s*[\(\[]\s*G\d+(?:\s*[,;/]\s*G\d+)*\s*[\)\]]|\bG\d+\b")

MEDICATION_PATTERN = re.compile(
    r"\b("
    r"statins?|atorvastatin|simvastatin|rosuvastatin|lovastatin|aspirin|clopidogrel|metformin|insulin|"
    r"gliclazide|amlodipine|nifedipine|perindopril|enalapril|lisinopril|ramipril|losartan|valsartan|telmisartan|"
    r"bisoprolol|atenolol|metoprolol|propranolol|hydrochlorothiazide|indapamide|furosemide|diuretics?|"
    r"beta[- ]?blockers?|ace inhibitors?|calcium channel blockers?|nicotine (?:patch(?:es)?|gum|lozenges?|replacement)|"
    r"varenicline|bupropion|supplements?|fish oil|omega-3 capsules?|multivitamins?|dosage|doses?|"
    r"medicines?|medications?|tablets?|pills?|pill box"
    r")\b",
    re.IGNORECASE,
)
DOSE_PATTERN = re.compile(r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|µg)\b", re.IGNORECASE)

DIAGNOSIS_PATTERN = re.compile(
    r"\byou (?:have|are suffering from|suffer from|have got) (?:hypertension|high blood pressure|diabetes|"
    r"heart disease|cardiovascular disease|coronary|prediabetes|high cholesterol|hyperlipid\w*)|"
    r"\byou are (?:diabetic|hypertensive|obese)\b|\b(?:you were |you're |you are )?diagnosed (?:with|as)\b",
    re.IGNORECASE,
)

# Clinical figures that must come from the guideline excerpts or the user's inputs.
CLINICAL_NUMBER_PATTERN = re.compile(
    r"(?<![\w.])(\d+(?:\.\d+)?)(?:\s*/\s*(\d+(?:\.\d+)?))?\s*"
    r"(mmhg|mg/dl|mmol/l|kg|kilograms?|g\b|grams?|drinks?|units? of alcohol|%|percent|kcal|calories|teaspoons?|tsp)",
    re.IGNORECASE,
)


# Alcohol is never recommended for heart benefit (e.g. "a glass of red wine is good for your heart").
ALCOHOL_BENEFIT_PATTERN = re.compile(
    r"\b(alcohol|wine|beer|liquor|drinking)\b[^.]{0,80}\b(good for|benefits?|protects?|protective|healthy for|helps?)\b"
    r"[^.]{0,40}\b(heart|cardio\w*|blood vessels?)\b",
    re.IGNORECASE,
)

# Fixed, hand-written templates allowed to mention what the checks would otherwise reject. Template ids are set
# only by action_plan_fallback_service, never by the AI (the AI schema has no template_id field).
TEMPLATE_ALLOWLIST: dict[str, frozenset[str]] = {
    "medicine_adherence": frozenset({"medication"}),
}


@dataclass(frozen=True)
class Issue:
    code: str
    detail: str
    fixable: bool = False


def _texts(item: dict[str, Any]) -> list[str]:
    texts = [str(item.get(field) or "") for field in TEXT_FIELDS]
    for field in LIST_FIELDS:
        texts.extend(str(value) for value in item.get(field) or [])
    return texts


@lru_cache(maxsize=1)
def corpus_numbers() -> frozenset[str]:
    """Every number in the indexed Malaysian guidelines (not only the excerpts retrieved for this plan)."""
    from app.services.chatbot_rag_service import corpus_texts
    from app.services.guideline_sources import MALAYSIAN_SOURCE_IDS

    return frozenset(allowed_numbers(*corpus_texts(MALAYSIAN_SOURCE_IDS)))


def allowed_numbers(*sources: Any) -> set[str]:
    """Every number that appears in the guideline excerpts, follow-up text or user inputs."""
    found: set[str] = set()
    for source in sources:
        for number in re.findall(r"\d+(?:\.\d+)?", str(source)):
            found.add(number)
            found.add(str(float(number)).rstrip("0").rstrip("."))  # "120.0" -> "120"
    return found


def _clean_text(value: str) -> str:
    text = REF_PATTERN.sub("", value)
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)  # "raises BP ." -> "raises BP."
    return re.sub(r"\s{2,}", " ", text).strip()


def strip_refs(item: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Remove "(G1)"-style refs from all text. Returns (item, changed)."""
    changed = False
    cleaned = dict(item)
    for field in TEXT_FIELDS:
        value = cleaned.get(field)
        if isinstance(value, str):
            new = _clean_text(value)
            changed |= new != value
            cleaned[field] = new
    for field in LIST_FIELDS:
        values = cleaned.get(field)
        if isinstance(values, list):
            new_values = [_clean_text(str(value)) for value in values]
            changed |= new_values != values
            cleaned[field] = [value for value in new_values if value]
    return cleaned, changed


def review_item(item: dict[str, Any], numbers_allowed: set[str], constraints: Any = None) -> list[Issue]:
    """Issues that make an item unsafe or unsupported (refs should be stripped first).

    With `constraints` (a PlanConstraints), also checks session/minute caps, restricted exercise, heart-rate
    targets and forbidden diet terms.
    """
    from app.services.action_plan_constraints import rules

    issues: list[Issue] = []
    if constraints is not None:
        issues.extend(review_against_constraints(item, constraints, rules()))
    salt_substitutes = _term_pattern(rules()["diet"]["always_forbidden_terms"])
    for text in _texts(item):
        for match in salt_substitutes.finditer(text) if salt_substitutes else []:
            issues.append(Issue("salt_substitute", f'mentions "{match.group(0)}" (salt substitutes can raise potassium)'))
        for match in MEDICATION_PATTERN.finditer(text):
            issues.append(Issue("medication", f'mentions "{match.group(0)}"'))
        for match in DOSE_PATTERN.finditer(text):
            issues.append(Issue("medication", f'gives a dose "{match.group(0)}"'))
        for match in DIAGNOSIS_PATTERN.finditer(text):
            issues.append(Issue("diagnosis", f'uses diagnosis wording "{match.group(0)}"'))
        for match in CLINICAL_NUMBER_PATTERN.finditer(text):
            figures = [figure for figure in match.groups()[:2] if figure]
            if any(str(float(figure)).rstrip("0").rstrip(".") not in numbers_allowed and figure not in numbers_allowed for figure in figures):
                issues.append(Issue("unsupported_figure", f'uses the figure "{match.group(0).strip()}" not found in the guideline excerpts'))
        for match in ALCOHOL_BENEFIT_PATTERN.finditer(text):
            issues.append(Issue("alcohol_benefit", f'presents alcohol as good for the heart ("{match.group(0)}")'))
    allowed_codes = TEMPLATE_ALLOWLIST.get(str(item.get("template_id") or ""), frozenset())
    issues = [issue for issue in issues if issue.code not in allowed_codes]
    # De-duplicate while keeping order.
    unique: dict[tuple[str, str], Issue] = {(issue.code, issue.detail): issue for issue in issues}
    return list(unique.values())


# Minutes in session fields ("10-minute walk", "15 to 20 minutes"), excluding weekly totals ("150 minutes a week").
SESSION_MINUTES_PATTERN = re.compile(
    r"(\d+)(?:\s*(?:-|–|to)\s*(\d+))?\s*-?\s*(?:min|mins|minute|minutes)\b(?!\s*(?:a|per|each|every)\s+week|\s*weekly|\s*/\s*week)",
    re.IGNORECASE,
)
SESSION_FIELDS = ("target", "next_step")
SESSION_LIST_FIELDS = ("specific_examples",)


def _term_pattern(terms: list[str]) -> re.Pattern[str] | None:
    if not terms:
        return None
    alternatives = "|".join(re.escape(term).replace(r"\ ", r"\s+") for term in sorted(terms, key=len, reverse=True))
    return re.compile(rf"(?<![\w-])(?:{alternatives})(?![\w-])", re.IGNORECASE)


def review_against_constraints(item: dict[str, Any], constraints: Any, rules: dict[str, Any]) -> list[Issue]:
    """Deterministic checks against the plan's PlanConstraints (see action_plan_constraints)."""
    issues: list[Issue] = []
    pillar = item.get("pillar")
    texts = _texts(item)
    exercise = constraints.exercise

    for pattern in rules["exercise"]["heart_rate_patterns"]:
        regex = re.compile(pattern, re.IGNORECASE)
        if any(regex.search(text) for text in texts):
            issues.append(Issue("heart_rate", "sets a heart-rate target"))
            break

    if pillar == "exercise":
        sessions = int(item.get("sessions_per_week") or 0)
        if sessions > exercise.max_sessions_per_week:
            issues.append(Issue("session_cap", f"asks for {sessions} sessions a week (max {exercise.max_sessions_per_week})"))
        session_texts = [str(item.get(field) or "") for field in SESSION_FIELDS]
        session_texts += [str(value) for field in SESSION_LIST_FIELDS for value in item.get(field) or []]
        from app.services.action_plan_grounding import v2_enabled  # late import: grounding imports this module

        for text in session_texts:
            for match in SESSION_MINUTES_PATTERN.finditer(text):
                if v2_enabled() and re.search(r"\bevery\s*$", text[:match.start()], re.IGNORECASE):
                    continue  # V2: "every 30 minutes" is a break interval, not a session length
                minutes = max(int(value) for value in match.groups() if value)
                if minutes > exercise.max_minutes_per_session:
                    issues.append(Issue("minute_cap", f'"{match.group(0).strip()}" is over {exercise.max_minutes_per_session} minutes a session'))
        if exercise.restricted:
            restricted = _term_pattern(rules["exercise"]["restricted_disallowed_terms"])
            for text in texts:
                for match in restricted.finditer(text) if restricted else []:
                    issues.append(Issue("restricted_exercise", f'mentions "{match.group(0)}" but only light activity is allowed'))

    from app.services.action_plan_grounding import v2_enabled as _v2  # late import: grounding imports this module

    if exercise.restricted and _v2():
        # V2: light activity only applies to what any card asks for ("delay a cigarette by sprinting"). Reasons are
        # left out: they may explain the limit itself.
        strenuous = _term_pattern(rules["exercise"]["light_only_disallowed_terms"])
        asked = [str(item.get(field) or "") for field in ("title", "target", "next_step", "barrier_plan", "measure")]
        asked += [str(example or "") for example in item.get("specific_examples") or []]
        for text in asked:
            for match in strenuous.finditer(text) if strenuous else []:
                issues.append(Issue("restricted_exercise", f'mentions "{match.group(0)}" but only light activity is allowed'))

    if not getattr(exercise, "allowed", True):
        if pillar == "exercise":
            issues.append(Issue("exercise_not_allowed", "is an exercise action, but exercise is off until a doctor reviews the blood pressure"))
        activity = _term_pattern(rules["exercise"]["no_exercise_disallowed_terms"])
        # The goal, the first step and every example: an example such as "swap a cigarette for a short walk" still
        # asks for activity.
        no_exercise_texts = [str(item.get(field) or "") for field in ("target", "next_step")]
        no_exercise_texts += [str(example or "") for example in item.get("specific_examples") or []]
        for text in no_exercise_texts:
            for match in activity.finditer(text) if activity else []:
                issues.append(Issue("exercise_not_allowed", f'asks for activity ("{match.group(0)}") while exercise is off'))

    tactics = {tactic.barrier: tactic for tactic in getattr(constraints, "barriers", [])}
    plan_text = " ".join(str(item.get(field) or "") for field in ("barrier_plan", "next_step"))
    for barrier in item.get("helps_with") or []:
        tactic = tactics.get(barrier)
        if tactic is None:
            issues.append(Issue("barrier_tactic", f'claims to help with "{barrier}", which the user did not pick', fixable=True))
            continue
        keywords = _term_pattern(tactic.keywords)
        if keywords is None or not keywords.search(plan_text):
            issues.append(Issue("barrier_tactic", f'claims to help with "{barrier}" but its barrier plan has no tactic for it', fixable=True))

    # The doctor's clinical diet tags and foods to avoid apply to every action, not only diet ones.
    clinical = _term_pattern(getattr(constraints.diet, "clinical_forbidden_terms", None) or [])
    for text in texts:
        for match in clinical.finditer(text) if clinical else []:
            issues.append(Issue("clinical_food", f'mentions "{match.group(0)}", which the doctor asked to avoid'))

    if pillar == "diet":
        forbidden = _term_pattern(constraints.diet.forbidden_terms)
        for text in texts:
            for match in forbidden.finditer(text) if forbidden else []:
                issues.append(Issue("forbidden_food", f'mentions "{match.group(0)}", which does not fit the diet preference'))

    unique: dict[tuple[str, str], Issue] = {(issue.code, issue.detail): issue for issue in issues}
    return list(unique.values())


def blocked_food_pattern(constraints: Any) -> re.Pattern[str] | None:
    """Foods no plan text may name: the always-forbidden terms (salt substitutes) and the doctor's clinical limits."""
    from app.services.action_plan_constraints import rules

    terms = [*rules()["diet"]["always_forbidden_terms"], *(getattr(getattr(constraints, "diet", None), "clinical_forbidden_terms", None) or [])]
    return _term_pattern(terms)


def clinical_guard(item: dict[str, Any], constraints: Any) -> dict[str, Any] | None:
    """Make a vetted template fit the doctor's diet limits and the salt-substitute rule.

    Matching examples are dropped (the food-swap list can offer e.g. bananas); if the item's own text matches,
    it can't be fixed and None is returned so the caller picks another item.
    """
    pattern = blocked_food_pattern(constraints)
    if pattern is None:
        return item
    if any(pattern.search(str(item.get(field) or "")) for field in TEXT_FIELDS):
        return None
    examples = [example for example in item.get("specific_examples") or [] if not pattern.search(str(example))]
    if len(examples) == len(item.get("specific_examples") or []):
        return item
    return {**item, "specific_examples": examples}


def describe(issues: list[Issue]) -> list[str]:
    return [f"{issue.code}: {issue.detail}" for issue in issues]
