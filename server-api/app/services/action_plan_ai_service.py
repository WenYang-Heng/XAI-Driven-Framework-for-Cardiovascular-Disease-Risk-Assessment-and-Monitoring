import hashlib
import json
import os
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from app.models import ActionPlanItemPayload, ActionPlanPayload
from app.services import ai_events, chatbot_rag_service, openai_models
from app.services.action_plan_constraints import PROMPT_EXCLUDE
from app.services.action_plan_pillars import PILLARS, allowed_pillars
from app.services.action_plan_lifestyle import lifestyle_topics
from app.services.action_plan_quality import allowed_numbers, corpus_numbers
from app.services.action_plan_usefulness import word_limits
from app.services.food_swaps import select_food_swaps
from app.services.openai_models import AICall
from app.services.guideline_sources import MALAYSIAN_SOURCE_IDS
from app.services.lab_units import cholesterol_text
from app.services.action_plan_factors import RiskFactor, bp_follow_up, ordered_factors, shap_drivers, without_excluded
from app.services.action_plan_grounding import v2_enabled


DEFAULT_ACTION_PLAN_MODEL = openai_models.DEFAULT_MODEL
# Low temperature for consistent plans, for models that take one (override with OPENAI_ACTION_PLAN_TEMPERATURE).
# Reasoning models get an effort instead (OPENAI_ACTION_PLAN_REASONING_EFFORT; rules in openai_models).
DEFAULT_TEMPERATURE = 0.2
# Bump when the prompt or output schema changes; saved with every plan (with a hash of the prompt text).
# PROMPT_VERSION is the legacy whole-plan prompt (kept as it is: the A4 baseline measures it); SLOTS_PROMPT_VERSION
# is the slot writer's prompt (ACTION_PLAN_GENERATOR=slots).
PROMPT_VERSION = "action-plan-2026-12-12"
SLOTS_PROMPT_VERSION = "action-plan-slots-2026-12-13"
# ACTION_PLAN_V2_ENABLED: the slots prompt with the Commit 4 rules (required checklist lines, slot-local refs, one
# distinct action per slot, hard word limits). The legacy prompt is never versioned by the flag.
SLOTS_PROMPT_VERSION_V2 = "action-plan-slots-v2-2026-12-22"
# ACTION_PLAN_V2_ENABLED: the first-steps-only request on an eligible New plan (action_plan_steps).
STEPS_PROMPT_VERSION = "action-plan-steps-v3-2026-12-22"
STEPS_MAX_OUTPUT_TOKENS = 1000
GENERATORS = ("rules", "legacy", "slots")
# The legacy prompt's word limits, frozen so its requests stay byte-identical. The usefulness check and the slots
# prompt read the current limits from the rules file (usefulness.word_limits).
LEGACY_WORD_LIMITS = {
    "title": 6, "summary": 20, "reason": 35, "next_step": 15, "barrier_plan": 20, "measure": 8, "timeframe": 5,
    "specific_examples": 8, "target": 8,
}
# Slot ids the slots schema accepts. A fixed list (not one per patient) so the schema, and with it the start of
# every request, is the same for every plan and OpenAI's prompt cache can reuse it. Ids are checked in Python.
SLOT_IDS = tuple(f"slot_{number}" for number in range(1, 11))
OPENAI_TIMEOUT_SECONDS = 45.0
EXCERPTS_PER_FACTOR = 2
MAX_EXCERPTS = 10
GENERAL_GUIDELINE_QUERY = "healthy living recommendations: salt, physical activity, alcohol, potassium, weight"


def action_plan_model() -> str:
    return os.getenv("OPENAI_ACTION_PLAN_MODEL", DEFAULT_ACTION_PLAN_MODEL)


def plan_generator() -> str:
    """ACTION_PLAN_GENERATOR: "rules" (default; the ready-made cards as written, AI only for a swap), "slots" (the planner
    decides every item and the AI writes their text) or "legacy" (the AI writes the whole plan)."""
    value = os.getenv("ACTION_PLAN_GENERATOR", "").strip().lower()
    return value if value in GENERATORS else "rules"


def temperature() -> float:
    return float(os.getenv("OPENAI_ACTION_PLAN_TEMPERATURE", DEFAULT_TEMPERATURE))


def is_reasoning_model(model: str | None = None) -> bool:
    return openai_models.is_reasoning_model(model or action_plan_model())


def reasoning_effort() -> str | None:
    return openai_models.reasoning_effort(action_plan_model(), os.getenv("OPENAI_ACTION_PLAN_REASONING_EFFORT"))


def _sampling() -> dict[str, Any]:
    """The sampling setting for a request: a temperature, or a reasoning effort for reasoning models. Other models
    get exactly the old {"temperature": ...}, so their requests (and cache keys) are unchanged."""
    return openai_models.request_settings(action_plan_model(), os.getenv("OPENAI_ACTION_PLAN_REASONING_EFFORT"), temperature())


def generation_settings(generator: str = "legacy") -> dict[str, Any]:
    """Saved in each plan's metadata so a plan can be traced to the prompt, model and settings that wrote it."""
    if generator == "rules":
        return {"ai_model": None}
    if generator == "slots":
        version, prompt = (SLOTS_PROMPT_VERSION_V2 if v2_enabled() else SLOTS_PROMPT_VERSION), _system_prompt_slots()
    else:
        version, prompt = PROMPT_VERSION, _system_prompt()
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12]
    settings: dict[str, Any] = {"prompt_version": f"{version}+{digest}", "ai_model": action_plan_model()}
    if is_reasoning_model():
        settings.update(temperature=None, reasoning_effort=reasoning_effort())
    else:
        settings["temperature"] = temperature()
    return settings


def openai_available() -> bool:
    return bool(os.getenv("OPENAI_API_KEY"))


def _client(**options: Any) -> Any:
    if not openai_available():
        raise RuntimeError("OPENAI_API_KEY is not configured")
    try:
        from openai import OpenAI
    except ImportError as error:
        raise RuntimeError("openai package is not installed") from error
    return OpenAI(api_key=os.getenv("OPENAI_API_KEY"), timeout=OPENAI_TIMEOUT_SECONDS, **options)


# ---------- One path for every AI call: disk cache (evaluation only) and token usage ----------
#
# ACTION_PLAN_AI_CACHE_DIR: a folder for cached responses, used only outside production. Meant for the synthetic
# evaluation (scripts/eval_action_plans.py): re-scoring a run then costs nothing. Never point it at real patients.
# ACTION_PLAN_AI_CACHE_MODE=replay: never call the API; a request that is not cached raises AICacheMiss.
CACHE_DIR_ENV = "ACTION_PLAN_AI_CACHE_DIR"
CACHE_MODE_ENV = "ACTION_PLAN_AI_CACHE_MODE"
# Request fields that change between identical requests; left out of the cache key if a caller ever sets them.
VOLATILE_REQUEST_KEYS = frozenset({"metadata", "user", "store", "prompt_cache_key", "safety_identifier"})


class AICacheMiss(RuntimeError):
    """Replay-only mode and the response is not cached. Never caught by the fallbacks: a replay run must stop."""


def _production() -> bool:
    value = os.getenv("ENV") or os.getenv("APP_ENV") or os.getenv("FASTAPI_ENV") or "development"
    return value.strip().lower() in {"production", "prod"}


def cache_dir() -> Path | None:
    """The response cache folder, or None (not set, or running in production)."""
    folder = os.getenv(CACHE_DIR_ENV)
    if not folder or _production():
        return None
    return Path(folder)


def replay_only() -> bool:
    return cache_dir() is not None and os.getenv(CACHE_MODE_ENV, "").strip().lower() == "replay"


def _cache_key(kind: str, payload: dict[str, Any]) -> str:
    stable = {key: value for key, value in payload.items() if key not in VOLATILE_REQUEST_KEYS}
    canonical = json.dumps({"kind": kind, **stable}, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _cache_read(kind: str, key: str) -> Any | None:
    folder = cache_dir()
    path = folder / f"{kind}-{key}.json" if folder else None
    if path is None or not path.exists():
        return None
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def _cache_write(kind: str, key: str, value: Any) -> None:
    folder = cache_dir()
    if folder is None:
        return
    folder.mkdir(parents=True, exist_ok=True)
    temporary = folder / f"{kind}-{key}.json.tmp"
    temporary.write_text(json.dumps(value, default=str, ensure_ascii=False), encoding="utf-8")
    temporary.replace(folder / f"{kind}-{key}.json")


@dataclass
class AIUsage:
    """Token counts for one plan (or swap). Counts only: never any prompt or response text."""

    calls: int = 0
    cache_hits: int = 0
    input_tokens: int = 0
    cached_input_tokens: int = 0
    # Input stored in OpenAI's prompt cache, billed at its own rate by GPT-5.6 and later (part of input_tokens).
    cache_write_tokens: int = 0
    output_tokens: int = 0
    # Hidden reasoning tokens of reasoning models: already included in output_tokens (and billed as output).
    reasoning_tokens: int = 0
    # The part sent to the API in this run (cache hits cost nothing).
    live_calls: int = 0
    live_input_tokens: int = 0
    live_cached_input_tokens: int = 0
    live_cache_write_tokens: int = 0
    live_output_tokens: int = 0

    def add(self, usage: dict[str, int], live: bool) -> None:
        self.calls += 1
        self.input_tokens += usage.get("input_tokens", 0)
        self.cached_input_tokens += usage.get("cached_input_tokens", 0)
        self.cache_write_tokens += usage.get("cache_write_tokens", 0)
        self.output_tokens += usage.get("output_tokens", 0)
        self.reasoning_tokens += usage.get("reasoning_tokens", 0)
        if live:
            self.live_calls += 1
            self.live_input_tokens += usage.get("input_tokens", 0)
            self.live_cached_input_tokens += usage.get("cached_input_tokens", 0)
            self.live_cache_write_tokens += usage.get("cache_write_tokens", 0)
            self.live_output_tokens += usage.get("output_tokens", 0)
        else:
            self.cache_hits += 1

    def as_dict(self) -> dict[str, int]:
        return asdict(self)


_current_usage: ContextVar[AIUsage | None] = ContextVar("action_plan_ai_usage", default=None)


@contextmanager
def track_usage() -> Iterator[AIUsage]:
    """Adds up the tokens of every AI call made inside the block."""
    usage = AIUsage()
    token = _current_usage.set(usage)
    try:
        yield usage
    finally:
        _current_usage.reset(token)


def _usage_counts(usage: Any) -> dict[str, int]:
    """openai_models.usage_counts, also for the dict kept in the evaluation cache (older entries lack some counts)."""
    if isinstance(usage, dict):
        return {key: int(usage.get(key) or 0) for key in openai_models.usage_counts(None)}
    return openai_models.usage_counts(usage)


def _finished(response: Any, reason: str | None) -> Any:
    if reason:
        raise openai_models.IncompleteResponse(f"response incomplete ({reason})")
    return response


def _record(usage: dict[str, int], live: bool) -> None:
    tracker = _current_usage.get()
    if tracker is not None:
        tracker.add(usage, live)


def _require_ai() -> None:
    """Fail fast before any retrieval or prompt building when the AI cannot be called (no key), unless every
    response will come from the cache (replay-only)."""
    if not replay_only():
        try:
            _client()
        except RuntimeError as error:
            ai_events.record("action_plan", "unavailable", ai_events.failure_reason(error))
            raise


@dataclass
class RequestCap:
    """At most one AI request (a regeneration, design §4.5). `sent` counts attempts, so a failed one is counted."""

    sent: int = 0


_request_cap: ContextVar[RequestCap | None] = ContextVar("action_plan_request_cap", default=None)


@contextmanager
def single_request() -> Iterator[RequestCap]:
    """Inside the block: one AI request at most, no SDK retries, and guideline search by keywords only (no
    embedding call). Callers skip their rewrites; a second request raises instead of being sent."""
    cap = RequestCap()
    token = _request_cap.set(cap)
    try:
        yield cap
    finally:
        _request_cap.reset(token)


def request_capped() -> bool:
    return _request_cap.get() is not None


def _create(**request: Any) -> Any:
    """Every action-plan AI call goes through here: cached when ACTION_PLAN_AI_CACHE_DIR is set (not in
    production), and its token usage is added to the current track_usage() block."""
    key = _cache_key("response", request) if cache_dir() else None
    if key:
        cached = _cache_read("response", key)
        if cached is not None:
            usage = _usage_counts(cached.get("usage"))
            _record(usage, live=False)
            return _finished(SimpleNamespace(output_text=cached["output_text"], usage=usage), cached.get("incomplete"))
        if replay_only():
            raise AICacheMiss(f"response not cached ({key[:12]})")
    cap = _request_cap.get()
    if cap is None:
        client = _client()
    else:
        if cap.sent:
            raise RuntimeError("only one AI request is allowed for this plan")
        client = _client(max_retries=0)
        cap.sent += 1
    call, started_at = AICall(), time.perf_counter()
    try:
        response = client.responses.create(**{**request, "store": False})  # OpenAI must not keep the patient's details
    except Exception as error:
        ai_events.record("action_plan", "unavailable", ai_events.failure_reason(error), request["model"])
        raise
    call.finish(response, started_at)
    usage = _usage_counts(getattr(response, "usage", None))
    _record(usage, live=True)
    incomplete = openai_models.incomplete_reason(response)
    ai_events.record("action_plan", "unavailable" if incomplete else "ai_answer", "cut_off" if incomplete else None, request["model"], call)
    if key:
        _cache_write("response", key, {
            "output_text": response.output_text, "usage": usage, "incomplete": incomplete,
            # Luna has no dated version: keep what the provider reported, and when.
            "model": getattr(response, "model", None), "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        })
    return _finished(response, incomplete)


def _search_guidelines(queries: dict[str, str], per_query: int, source_ids: Any) -> dict[str, list[dict[str, Any]]]:
    """Guideline retrieval, cached like AI responses: it embeds the queries with an OpenAI call, so a replay run
    must not repeat it (and must get the same excerpts, or every request would miss the cache)."""
    local_only = {"semantic": False} if request_capped() else {}
    payload = {"queries": queries, "per_query": per_query, "source_ids": sorted(source_ids or []), **local_only}
    key = _cache_key("guideline_search", payload) if cache_dir() else None
    if key:
        cached = _cache_read("retrieval", key)
        if cached is not None:
            return cached
        if replay_only():
            raise AICacheMiss(f"guideline search not cached ({key[:12]})")
    hits = chatbot_rag_service.search_guidelines(queries, per_query=per_query, source_ids=source_ids, **local_only)
    if key:
        _cache_write("retrieval", key, hits)
    return hits


def _shared_context(
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    factors: list[RiskFactor],
    excerpts: list[dict[str, Any]],
    preferences: dict[str, Any] | None,
    constraints: Any = None,
    topics: list[RiskFactor] | None = None,
) -> dict[str, Any]:
    drivers = shap_drivers(assessment)
    context: dict[str, Any] = {
        "assessment": _assessment_context(assessment),
        "assessment_input": _input_context(assessment_input),
        # Already in plan order: follow-up first, then the model's SHAP drivers, then the rest.
        "flagged_factors": [
            {
                "factor_key": factor.key,
                "factor": factor.label,
                "detail": factor.for_ai,
                "model_driver_rank": drivers[factor.key].rank if factor.key in drivers else None,
                "pillars": list(allowed_pillars(factor.key)),
            }
            for factor in factors
        ],
        # Everyday Malaysian swaps matching the flagged factors and the user's diets; use them in diet items.
        "local_food_swaps": select_food_swaps(
            [factor.key for factor in factors], (preferences or {}).get("diets") or [], limit=8
        ),
        # Everyday topics (not risk drivers) for any room left after the flagged factors.
        "lifestyle_topics": [
            {"factor_key": topic.key, "topic": topic.label, "detail": topic.detail, "pillars": list(allowed_pillars(topic.key))}
            for topic in topics or []
        ],
        "user_preferences": _preferences_context(preferences),
        "bp_follow_up_from_guideline": bp_follow_up(assessment_input),
        "guideline_excerpts": [
            {key: excerpt[key] for key in ("ref", "source", "page", "section", "text")} for excerpt in excerpts
        ],
    }
    if constraints is not None:
        # Limits decided by rules before this call; the plan must stay inside them.
        context["constraints"] = _limits_context(constraints, PROMPT_EXCLUDE)
        required = constraints.habits.required_factor_keys
        if "bp_urgent" in required:
            # Very high blood pressure: no exercise; a high-priority "see your doctor soon" habit instead.
            context["flagged_factors"].insert(0, BP_URGENT_FACTOR)
        elif "activity_safety" in required:
            # Its own habits factor, so the "ask your doctor" item is not filed under an exercise factor.
            context["flagged_factors"].append(ACTIVITY_SAFETY_FACTOR)
    return context


ACTIVITY_SAFETY_FACTOR = {
    "factor_key": "activity_safety",
    "factor": "Activity safety",
    "detail": "Exercise is restricted to light activity until a doctor advises which activity is safe.",
    "model_driver_rank": None,
    "pillars": ["habits"],
}


BP_URGENT_FACTOR = {
    "factor_key": "bp_urgent",
    "factor": "Very high blood pressure",
    "detail": "The reading is in the range the guideline says needs a doctor's evaluation soon. No exercise actions until then.",
    "model_driver_rank": None,
    "pillars": ["habits"],
}


def _factor_keys(factors: list[RiskFactor], constraints: Any) -> list[str]:
    keys = [factor.key for factor in factors]
    required = constraints.habits.required_factor_keys if constraints is not None else []
    if "bp_urgent" in required:
        keys.insert(0, "bp_urgent")
    elif "activity_safety" in required:
        keys.append("activity_safety")
    return keys


ALL_BARRIERS = ["busy", "low_energy", "cost", "forgetful", "motivation"]


def _barriers(preferences: dict[str, Any] | None) -> list[str]:
    """Barriers the user picked (the schema's helps_with may only use these)."""
    return [barrier for barrier in (preferences or {}).get("main_barriers") or [] if barrier in ALL_BARRIERS] or ALL_BARRIERS


def _open_pillars(constraints: Any) -> list[str]:
    """Pillars the AI may use: no exercise when blood pressure is very high."""
    if constraints is not None and not constraints.exercise.allowed:
        return [pillar for pillar in PILLARS if pillar != "exercise"]
    return list(PILLARS)


def generate_ai_action_plan(
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    preferences: dict[str, Any] | None = None,
    constraints: Any = None,
) -> tuple[ActionPlanPayload, set[str]]:
    """The plan, plus every number the quality check may accept (from excerpts, follow-up and inputs)."""
    _require_ai()
    factors = without_excluded(ordered_factors(assessment, assessment_input), constraints)
    topics = lifestyle_topics(assessment_input, preferences, constraints)
    excerpts = _guideline_excerpts([*factors, *topics])
    factor_keys = _factor_keys(factors, constraints) + [topic.key for topic in topics]

    response = _create(
        model=action_plan_model(),
        **_sampling(),
        input=[
            {"role": "system", "content": _system_prompt()},
            {
                "role": "user",
                "content": json.dumps(
                    _shared_context(assessment, assessment_input, factors, excerpts, preferences, constraints, topics), default=str
                ),
            },
        ],
        text={
            "format": {
                "type": "json_schema",
                "name": "action_plan",
                "schema": _action_plan_schema(factor_keys, _open_pillars(constraints), _barriers(preferences)),
                "strict": True,
            }
        },
    )

    parsed = json.loads(response.output_text)
    by_ref = {excerpt["ref"]: excerpt for excerpt in excerpts}
    for item in parsed.get("items", []):
        item["guideline_sources"] = _sources_for_refs(item.pop("source_refs", []), by_ref)
    return ActionPlanPayload(**parsed), _numbers_allowed(excerpts, assessment_input, factors)


def generate_ai_alternative_item(
    assessment: dict[str, Any],
    assessment_input: dict[str, Any],
    current_item: dict[str, Any],
    other_titles: list[str],
    preferences: dict[str, Any] | None = None,
    feedback: list[str] | None = None,
    constraints: Any = None,
) -> tuple[ActionPlanItemPayload, set[str]]:
    """One replacement action for the same factor as `current_item`, different from it and the others.

    `feedback` lists problems the quality check found in a previous attempt, so the AI can avoid them.
    """
    _require_ai()
    all_factors = [
        *without_excluded(ordered_factors(assessment, assessment_input), constraints),
        *lifestyle_topics(assessment_input, preferences, constraints),
    ]
    key = current_item.get("factor_key") or "general"
    factors = [factor for factor in all_factors if factor.key == key] or all_factors[:1]
    excerpts = _guideline_excerpts(factors)

    context = _shared_context(assessment, assessment_input, factors, excerpts, preferences, constraints)
    context["replace_item"] = {
        field: current_item.get(field) for field in ("title", "factor", "pillar", "next_step", "specific_examples")
    }
    context["other_items_in_plan"] = other_titles
    if feedback:
        context["fix_these_problems"] = feedback

    response = _create(
        model=action_plan_model(),
        **_sampling(),
        input=[
            {"role": "system", "content": _system_prompt() + "\n\n" + _alternative_instructions()},
            {"role": "user", "content": json.dumps(context, default=str)},
        ],
        text={
            "format": {
                "type": "json_schema",
                "name": "action_item",
                "schema": _item_schema([key], [current_item.get("pillar") or allowed_pillars(key)[0]], _barriers(preferences)),
                "strict": True,
            }
        },
    )
    parsed = json.loads(response.output_text)
    by_ref = {excerpt["ref"]: excerpt for excerpt in excerpts}
    parsed["guideline_sources"] = _sources_for_refs(parsed.pop("source_refs", []), by_ref)
    return ActionPlanItemPayload(**parsed), _numbers_allowed(excerpts, assessment_input, all_factors)


def _numbers_allowed(
    excerpts: list[dict[str, Any]], assessment_input: dict[str, Any], factors: list[RiskFactor]
) -> set[str]:
    # Factor details carry values derived from the inputs (e.g. the estimated BMI), so they count too. Figures
    # anywhere in the indexed guideline corpus are accepted, not only those in the retrieved excerpts.
    return set(corpus_numbers()) | allowed_numbers(
        *(excerpt["text"] for excerpt in excerpts),
        *(factor.detail for factor in factors),
        bp_follow_up(assessment_input) or "",
        _input_context(assessment_input),
    )


PREFERENCE_TEXT = {
    "time_per_day": {"5-10": "5 to 10 minutes a day", "15-20": "15 to 20 minutes a day", "30+": "30 minutes or more a day"},
    "main_barriers": {
        "busy": "a busy schedule",
        "low_energy": "low energy or tiredness",
        "cost": "cost (prefers free or low-cost options)",
        "forgetful": "forgetting to do it",
        "motivation": "staying motivated",
    },
    "readiness": {
        "start_small": "wants to start small",
        "somewhat_ready": "somewhat ready for change",
        "very_ready": "very ready for change",
    },
    "diets": {
        "halal": "eats halal food only",
        "vegetarian": "vegetarian (no meat, poultry or fish)",
    },
}


def _preferences_context(preferences: dict[str, Any] | None) -> dict[str, str] | None:
    if not preferences:
        return None
    context: dict[str, str] = {}
    for field, value in preferences.items():
        if field not in PREFERENCE_TEXT:
            continue
        values = value if isinstance(value, list) else [value]
        words = [PREFERENCE_TEXT[field].get(str(item), str(item)) for item in values]
        if field == "diets" and not words:
            words = ["no dietary restriction"]
        context[field] = "; ".join(words)
    return context


def _alternative_instructions() -> str:
    return """
Replacement task:
- Write exactly ONE action item that replaces replace_item. It must address the same factor (use the same
  factor_key) but take a clearly different approach: a different activity, food swap or routine. Do not
  repeat replace_item's title, next_step or examples, and do not duplicate other_items_in_plan.
- All content, safety and preference rules above still apply.
- If fix_these_problems is present, a previous version broke the rules listed there; make sure this one does not.
""".strip()


def _guideline_excerpts(factors: list) -> list[dict[str, Any]]:
    """Retrieve guideline passages for each flagged factor and give each a short ref (G1, G2, ...)."""
    queries = {factor.key: factor.guideline_query for factor in factors} or {"general": GENERAL_GUIDELINE_QUERY}
    hits_by_factor = _search_guidelines(queries, EXCERPTS_PER_FACTOR, MALAYSIAN_SOURCE_IDS)

    excerpts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for key in queries:
        for hit in hits_by_factor.get(key, []):
            if hit["id"] in seen or len(excerpts) >= MAX_EXCERPTS:
                continue
            seen.add(hit["id"])
            excerpts.append(
                {
                    "ref": f"G{len(excerpts) + 1}",
                    "source": hit["source_name"],
                    "page": hit.get("page"),
                    "section": hit.get("topic") or "",
                    "text": hit["content"],
                }
            )
    return excerpts


def _sources_for_refs(refs: list[str], by_ref: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    sources = []
    for ref in dict.fromkeys(refs):  # de-duplicate, keep order
        excerpt = by_ref.get(ref)
        if excerpt:  # drop refs the model invented
            sources.append(
                {"source_name": excerpt["source"], "page": excerpt["page"], "section": excerpt["section"]}
            )
    return sources


# The writer's privacy rule: it is told what to work on, never which condition, medicine or diagnosis is behind it. The rules that
# plan the actions run in the app and may use everything. (The chat has its own rule: it answers questions about the patient's own
# result, so it gets the facts a question needs; see chatbot_service._patient_context.)
_AI_INPUTS = {
    "age", "sex", "height_cm", "weight", "weight_category", "bp_input_type", "systolic_bp", "diastolic_bp", "bp_category",
    "cholesterol_input_type", "total_cholesterol", "cholesterol_category", "glucose_category", "smoking_status", "cigarettes_per_day",
    "activity_level", "alcohol_intake",
}
_FACTOR_NAMES = {
    "blood_pressure": "Blood pressure", "smoking": "Smoking", "cholesterol": "Cholesterol", "glucose": "Blood sugar", "weight": "Body weight",
    "activity": "Physical activity", "alcohol": "Alcohol",
}
_HEALTH_HISTORY = re.compile(r"diabet|diagnos|stroke|heart (?:disease|condition)|medic|tablet", re.IGNORECASE)


def _assessment_context(assessment: dict[str, Any]) -> dict[str, Any]:
    """The result and what raises it, by name. The stored explanation is not passed on: its texts can name a condition."""
    return {
        "risk_score": assessment.get("risk_score"),
        "risk_category": assessment.get("risk_category"),
        "raising_the_estimate_biggest_first": [_FACTOR_NAMES[key] for key in shap_drivers(assessment) if key in _FACTOR_NAMES],
    }


def _input_context(assessment_input: dict[str, Any]) -> dict[str, Any]:
    """Only the health inputs on the list; a new column is left out until someone adds it there.
    Cholesterol is saved in mg/dL and given in mmol/L, the unit the plan must use."""
    return {
        key: cholesterol_text(value) if key == "total_cholesterol" and value is not None else value
        for key, value in assessment_input.items()
        if key in _AI_INPUTS
    }


def _limits_context(constraints: Any, exclude: dict[str, Any]) -> dict[str, Any]:
    """The plan's limits without what they were worked out from: safety answers and the doctor's diet tags name conditions and
    medicines. The words to avoid because of a tag are still in `diet.clinical_forbidden_terms`."""
    limits = constraints.model_dump(exclude=exclude)
    limits["exercise"].pop("screening_flags", None)
    for name in ("acknowledged_safety_flags", "clinical_diet_tags"):
        (limits.get("doctor") or {}).pop(name, None)
    return limits


def _system_prompt() -> str:
    prompt = """
You write practical cardiovascular self-management action plans for general (non-clinician) users in Malaysia.
The input contains the user's screening result, their health inputs, the risk factors flagged from those inputs,
and excerpts from Malaysian clinical practice guidelines (each with a ref such as "G1").

Pillar rules (the plan is organised into Exercise, Diet and Habits):
- Give every item a pillar: "exercise" (physical activity), "diet" (food and drink) or "habits" (monitoring,
  smoking, alcohol, check-ups, routines). An item's pillar must be one of its factor's "pillars".
- Produce at least one item for each of the three pillars (3 to 6 items in total), except exercise when
  constraints.exercise.allowed is false (then no exercise items at all). A factor with two pillars
  (e.g. blood pressure: a lower-salt diet item and a home BP monitoring habit) may produce one item in each.
  If no flagged factor fits a pillar, add a simple prevention item for it with factor_key "general".
- Diet items: use Malaysian foods and eating-out situations; prefer the swaps in local_food_swaps. Pair any
  "eat less" item with at least one positive "add" diet item when there is room: more vegetables and fruit,
  fish, whole grains, or the Malaysian Suku-Suku Separuh (#QuarterQuarterHalf) plate.
- lifestyle_topics (healthy plate, muscle strength, sleep, stress, less sitting, fish) are not risk drivers.
  Use them only for room left after the flagged factors, with factor_key set to the topic's factor_key. Never
  say the model found them raise the estimate.

Content rules:
- Build the plan around flagged_factors, in the order given (most important first). The order comes from the
  risk model's SHAP explanation: model_driver_rank 1 is the factor that raises this user's estimate most.
  Keep that order. Usually one item per factor and pillar. Combine closely related factors only when it
  makes the plan simpler. Set each item's factor_key to the factor_key of the factor it addresses, or
  "general" for a prevention item that is not tied to one factor.
- reason is shown on the card as "Why this matters for you", next to the model's risk-driver rank (the app adds
  the rank itself, so do not repeat it). Connect it to the user's own value when there is one.
- If nothing is flagged, write a short prevention plan (activity, healthy eating, regular blood pressure checks).
- Ground each item's reason and targets in the guideline excerpts when one is relevant, and list the refs you
  used in source_refs. Use an empty source_refs list when no excerpt supports the item. Never cite a ref
  that is not in the input. Never write refs such as "(G1)" inside any text field; the app shows sources itself.
- Only use numeric targets (for example minutes of activity per week, drinks per day, follow-up timing, home
  blood pressure routine) that appear in the excerpts or in bp_follow_up_from_guideline. Do not invent figures.
- If bp_follow_up_from_guideline is set, the blood pressure item must say to have the reading checked by a
  healthcare provider in that timeframe.
- Be specific and local: name concrete foods, swaps and routines common in Malaysia (for example less kuah or
  gravy, plain water instead of sweetened drinks, brown rice, ulam, tempeh, fruit instead of kuih), short
  walks, chair exercises, stairs. Avoid vague advice such as "eat healthy" or "exercise more".
- Each item needs a concrete next_step the user can do this week, a realistic barrier_plan, and a countable
  measure written as an instruction in sentence case that starts with a verb (for example "Log your walks
  this week", "Log your home BP readings", "Log your doctor visit").
- The plan title may only name topics that have an item in this plan (do not mention smoking, alcohol or
  weight unless an item covers it).
- Write reason in plain language and connect it to the user's own value from flagged_factors.

<<LENGTH_RULES>>

Goal rules (the app shows each action as one simple goal the user ticks off on the days they do it):
- target: one short, concrete habit with its size, e.g. "10-minute brisk walk", "plain water instead of one
  sweet drink", "2 home BP readings". No more than <<TARGET_WORDS>> words, in sentence case. A one-off task starts with a
  verb, e.g. "Complete 1 doctor consultation".
- sessions_per_week: how many times a week (1 to 7). Start small means 2 to 3; a one-off task (such as
  booking a check-up) is 1.
- suggested_days: exactly sessions_per_week weekdays, spread out (e.g. 3 -> monday, wednesday, friday);
  an empty list only for a one-off task.
- The goal is a comfortable starting point that matches next_step. Do not plan weeks ahead or describe how it
  will grow.

Personalisation rules (when user_preferences is given):
- time_per_day: size every next_step so it fits the time the user said they have each day.
- main_barriers: the user may list several; constraints.barriers gives the tactic for each. Make each
  barrier_plan use the tactic for the barrier most relevant to that item, set helps_with to the barriers its
  barrier_plan really addresses (empty if none), and cover every listed barrier in at least one item.
- readiness: if they want to start small, write 2 to 3 items, mark them "easy" where possible, and keep each
  next_step very small. If very ready, items may be more ambitious but must stay realistic.
- diets: every food example must fit all of them. Halal: no pork, lard or alcohol. Vegetarian: no meat,
  poultry or fish (use tofu, tempeh, dhal, eggs or dairy instead).

Constraint rules (when constraints is given; these limits were set by rules and are not negotiable):
- Exercise items: sessions_per_week never above constraints.exercise.max_sessions_per_week; no session longer
  than constraints.exercise.max_minutes_per_session minutes (weekly totals such as "150 minutes a week" are
  fine in reason). Describe intensity with constraints.exercise.intensity_description (the talk test); never
  give heart-rate numbers, bpm or "% of max".
- If constraints.exercise.allowed is false: write NO exercise items and do not ask for any physical activity in
  any item. When constraints.exercise.restricted_reason is "very_high_blood_pressure", the first item is the
  "bp_urgent" habit (pillar "habits", priority "high"): see a doctor soon about the blood pressure reading, within
  the timing in bp_follow_up_from_guideline.
- If constraints.exercise.restricted is true: exercise items use only light activity (easy walking,
  gentle stretching); never brisk, jogging, running or vigorous activity. The item about asking a doctor
  which activity is safe uses factor_key "activity_safety" and pillar "habits".
- Diet items: never use any word in constraints.diet.forbidden_terms; focus on constraints.diet.focus.
- No item, in any pillar, may use a word in constraints.diet.clinical_forbidden_terms (the user's doctor asked
  them to avoid these). Never suggest salt substitutes or potassium salt.
- Include a habits item for each requirement in constraints.habits.required.
- constraints.doctor (when present) holds the user's doctor's standing instructions: include an item for each
  factor_key in constraints.doctor.topics_include; never write about constraints.doctor.topics_exclude.

Safety rules:
- This is a screening estimate, not a diagnosis. Do not diagnose disease or say the user "has" a condition.
- Do not recommend, name, start, stop or change any medication or supplement, and do not write about taking
  medicines at all (the app adds a fixed, hand-written medicine item when it applies).
- Never present alcohol as good for the heart or suggest drinking for health; for people who drink, the
  advice is to cut down or avoid it.
- Do not make emergency claims. Use the provided risk_score and risk_category; do not invent new ones.
- Encourage professional follow-up for high risk, readings at or above guideline thresholds, or unclear values.
Return only JSON matching the schema.
""".strip()
    limits = LEGACY_WORD_LIMITS
    return prompt.replace("<<LENGTH_RULES>>", _length_rules(limits)).replace("<<TARGET_WORDS>>", str(limits["target"]))


def _length_rules(limits: dict[str, int]) -> str:
    """A prompt's length rules from a set of word limits (legacy: LEGACY_WORD_LIMITS; slots: the rules file)."""
    return (
        "Length rules (the app shows these on small cards; be brief and plain, no filler):\n"
        f"- title: at most {limits['title']} words. summary: one sentence, at most {limits['summary']} words.\n"
        f"- reason: at most 2 short sentences (about {limits['reason']} words). next_step: at most {limits['next_step']} words.\n"
        f"- barrier_plan: at most {limits['barrier_plan']} words. measure: at most {limits['measure']} words. "
        f"timeframe: at most {limits['timeframe']} words.\n"
        f"- specific_examples: 3 or 4 items, each at most {limits['specific_examples']} words."
    )


def _action_plan_schema(factor_keys: list[str], pillars: list[str] | None = None, barriers: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "title": {"type": "string"},
            "summary": {"type": "string"},
            "items": {
                "type": "array",
                "items": _item_schema(factor_keys, pillars, barriers),
                "minItems": 2,
                "maxItems": 6,
            },
            "disclaimer": {"type": "string"},
        },
        "required": ["title", "summary", "items", "disclaimer"],
    }


def _item_schema(factor_keys: list[str], pillars: list[str] | None = None, barriers: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "title": {"type": "string"},
            "priority": {"type": "string", "enum": ["low", "medium", "high"]},
            "factor": {"type": "string"},
            "factor_key": {"type": "string", "enum": list(dict.fromkeys([*factor_keys, "general"]))},
            "pillar": {"type": "string", "enum": list(pillars or PILLARS)},
            "difficulty": {"type": "string", "enum": ["easy", "moderate", "hard"]},
            "reason": {"type": "string"},
            "timeframe": {"type": "string"},
            "specific_examples": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 1,
                "maxItems": 4,
            },
            "next_step": {"type": "string"},
            "barrier_plan": {"type": "string"},
            "measure": {"type": "string"},
            "target": {"type": "string"},
            "sessions_per_week": {"type": "integer", "enum": [1, 2, 3, 4, 5, 6, 7]},
            "suggested_days": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"],
                },
            },
            "helps_with": {"type": "array", "items": {"type": "string", "enum": list(barriers or ALL_BARRIERS)}},
            "source_refs": {"type": "array", "items": {"type": "string"}},
        },
        "required": [
            "title",
            "priority",
            "factor",
            "factor_key",
            "pillar",
            "difficulty",
            "reason",
            "timeframe",
            "specific_examples",
            "next_step",
            "barrier_plan",
            "measure",
            "target",
            "sessions_per_week",
            "suggested_days",
            "helps_with",
            "source_refs",
        ],
    }


# ---------- Slots generator (phase C3): the planner decides every item, the AI writes only the text ----------

SLOT_TEXT_FIELDS = ("title", "factor", "difficulty", "reason", "timeframe", "specific_examples", "next_step",
                    "barrier_plan", "measure", "target")
# Constraint fields the slot writer does not need: the planner already applied the caps, required habits, barrier
# assignment and the doctor's topics.
SLOTS_PROMPT_EXCLUDE: dict[str, Any] = {
    "why": True,
    "barriers": True,
    "habits": True,
    "max_items": True,
    "items_per_pillar": True,
    "doctor": {"why", "max_minutes", "max_sessions", "topics_include", "topics_exclude", "review_flags", "follow_up_timing"},
}


_V2_SLOT_RULES = """
Plan-wide rules (text that breaks them is rejected and replaced by the app's own wording):
- The word limits above are hard limits, not suggestions. Aim for 12 words in next_step and 6 in measure.
- Never split the goal into parts or give a smaller amount, in any field or example: for "2 home BP readings" do not
  write "take one reading on Monday"; write "take your readings on Monday and Thursday", or no amount.
- Always write a cholesterol value with its unit, mmol/L.
- If a slot lists required_examples, put each of them in specific_examples exactly as written; they are checklist
  items the app requires on that card. Add your own examples only after them, 4 in total at most.
- If a slot has also_covers, name each of those factors (or what to do about it) in the reason or an example.
- source_refs may only use refs from that slot's own guideline_excerpts. A ref from another slot is rejected.
- Every slot must be a different action. Do not give two slots the same activity, timing and food in other words,
  and in a rewrite do not restate replace_text in other words.
"""


def _system_prompt_slots() -> str:
    limits = word_limits()
    return f"""
You write the text of practical cardiovascular self-management actions for general (non-clinician) users in
Malaysia. The app has already decided every action: its slot, risk factor, pillar (exercise, diet or habits), goal,
the barrier it must handle and how. You write only the wording, one entry per slot in `slots`, using its slot_id.

Writing rules:
- Write each slot's action about its factor. If also_covers is given, the action must also help with those
  factors, and say so naturally in the reason (one action, not a list of separate tasks).
- reason is shown as "Why this matters for you": connect it to the user's own value, quoting one of the slot's
  patient_values when any are given (for example their reading, BMI or activity level).
- target describes the slot's goal exactly as given: same activity, same size and count. next_step is one concrete
  first step for this week that leads to that goal.
- barrier_plan handles the slot's barrier using its technique (technique_hint); write it as a short, practical
  sentence for this user, not the technique's name. If the slot has no barrier, give a realistic plan for the most
  likely obstacle.
- measure is a countable instruction in sentence case that starts with a verb (for example "Log your walks").
- tone_example is the vetted wording of a similar action: match its brevity and tone, never copy it.
- Be specific and local: name Malaysian foods, drinks, swaps and routines (less kuah, teh kurang manis, ulam,
  brown rice, tempeh, fruit instead of kuih); prefer the swaps in local_food_swaps for diet slots. Avoid vague
  advice such as "eat healthy" or "exercise more".
- Use only the numbers in the slot's numbers_allowed for clinical figures (mmHg, kg, grams, drinks, %). Do not invent
  figures. List the excerpt refs you used in source_refs (only refs given for that slot, or an empty list); never
  write refs such as "(G1)" inside any text field.

Length rules (the app shows these on small cards; be brief and plain, no filler):
- title: at most {limits['title']} words. reason: at most 2 short sentences (about {limits['reason']} words).
- next_step: at most {limits['next_step']} words. barrier_plan: at most {limits['barrier_plan']} words.
- measure: at most {limits['measure']} words. timeframe: at most {limits['timeframe']} words. target: at most {limits['target']} words.
- specific_examples: 3 or 4 items, each at most {limits['specific_examples']} words.
{_V2_SLOT_RULES if v2_enabled() else ""}
Safety and limit rules (constraints holds the limits set by rules and the user's doctor; they are not negotiable):
- This is a screening estimate, not a diagnosis. Do not diagnose disease or say the user "has" a condition.
- Do not recommend, name, start, stop or change any medication or supplement, and do not write about medicines.
- Never present alcohol as good for the heart; for people who drink, the advice is to cut down or avoid it.
- Never suggest salt substitutes or potassium salt. Do not make emergency claims.
- Exercise slots: describe intensity with constraints.exercise.intensity_description (the talk test); never give
  heart-rate numbers, bpm or "% of max". If constraints.exercise.restricted is true, only light activity (easy
  walking, gentle stretching); never brisk, jogging, running or vigorous activity.
- If constraints.exercise.allowed is false, no slot may ask for any physical activity, in any field or example.
- Diet: every food example must fit user_preferences.diets (halal: no pork, lard or alcohol; vegetarian: no meat,
  poultry or fish). Never use a word in constraints.diet.forbidden_terms in a diet slot, or a word in
  constraints.diet.clinical_forbidden_terms anywhere (the user's doctor asked them to avoid these).
Return only JSON matching the schema.
""".strip()


def _slot_text_schema() -> dict[str, Any]:
    """One slot's text. The same for every plan (fixed slot_id list), so it never busts the prompt cache."""
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "slot_id": {"type": "string", "enum": list(SLOT_IDS)},
            "title": {"type": "string"},
            "factor": {"type": "string"},
            "difficulty": {"type": "string", "enum": ["easy", "moderate", "hard"]},
            "reason": {"type": "string"},
            "timeframe": {"type": "string"},
            "specific_examples": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 4},
            "next_step": {"type": "string"},
            "barrier_plan": {"type": "string"},
            "measure": {"type": "string"},
            "target": {"type": "string"},
            "source_refs": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["slot_id", *SLOT_TEXT_FIELDS, "source_refs"],
    }


def _slots_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {"items": {"type": "array", "items": _slot_text_schema(), "minItems": 1, "maxItems": len(SLOT_IDS)}},
        "required": ["items"],
    }


def _slot_context(item: Any, factors: dict[str, RiskFactor]) -> dict[str, Any]:
    """What the AI needs to write one slot (no structural decisions to make)."""
    def label(key: str) -> str:
        return factors[key].label if key in factors else key.replace("_", " ")

    return {
        "slot_id": item.slot_id,
        "factor": label(item.factor_key),
        "factor_details": [factors[key].for_ai for key in item.covered_keys if key in factors],
        "also_covers": [label(key) for key in item.also_covers],
        "patient_values": [term for term in item.personal_terms if not _HEALTH_HISTORY.search(term)],
        "pillar": item.pillar,
        "goal": {"target": item.target_size, "sessions_per_week": item.sessions_per_week, "suggested_days": item.suggested_days},
        "barrier": PREFERENCE_TEXT["main_barriers"].get(item.barrier, item.barrier) if item.barrier else None,
        "technique_hint": item.technique_hint,
        "more_barriers": [
            {"barrier": PREFERENCE_TEXT["main_barriers"].get(entry["barrier"], entry["barrier"]), "technique_hint": entry["technique_hint"]}
            for entry in item.extra_barriers
        ],
        "guideline_excerpts": [{key: excerpt[key] for key in ("ref", "source", "page", "section", "text")} for excerpt in item.excerpts],
        "numbers_allowed": sorted(item.numbers_allowed, key=lambda number: (float(number), number)),
        "tone_example": item.template.get("title") or "",
        **({"required_examples": _required_examples(item)} if v2_enabled() else {}),
    }


def _required_examples(item: Any) -> list[str]:
    """The checklist lines the allocation put on this card (action_plan_allocation): they must stay on it."""
    from app.services.action_plan_allocation import PHRASE_ORDER

    examples = item.template.get("specific_examples") or []
    return [phrase for phrase in PHRASE_ORDER if phrase in examples]


def _slots_request_context(slots: list[Any], context: dict[str, Any]) -> dict[str, Any]:
    from app.services.action_plan_planner import factors_by_key

    assessment = context["assessment"]
    assessment_input = context["assessment_input"]
    preferences = context.get("preferences")
    constraints = context.get("constraints")
    factors = factors_by_key(assessment, assessment_input, preferences or {}, constraints)
    covered = list(dict.fromkeys(key for item in slots for key in item.covered_keys))
    request: dict[str, Any] = {
        "assessment": _assessment_context(assessment),
        "user_preferences": _preferences_context(preferences),
        "bp_follow_up_from_guideline": bp_follow_up(assessment_input),
        "local_food_swaps": select_food_swaps(covered, (preferences or {}).get("diets") or [], limit=8),
        "slots": [_slot_context(item, factors) for item in slots],
    }
    if constraints is not None:
        request["constraints"] = _limits_context(constraints, SLOTS_PROMPT_EXCLUDE)
    return request


def _slot_request(user_context: dict[str, Any], extra_instructions: str = "") -> dict[str, Any]:
    system = _system_prompt_slots() + (f"\n\n{extra_instructions}" if extra_instructions else "")
    return {
        "model": action_plan_model(),
        **_sampling(),
        "input": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user_context, default=str, ensure_ascii=False)},
        ],
        "text": {"format": {"type": "json_schema", "name": "action_slots", "schema": _slots_schema(), "strict": True}},
    }


def parse_slot_texts(output_text: str, slots: list[Any]) -> dict[str, dict[str, Any]]:
    """{slot_id: text} for the slots sent. An unknown slot_id, a slot_id that appears twice, or an entry with the
    wrong shape is dropped, so that slot keeps its vetted template."""
    try:
        entries = json.loads(output_text).get("items") or []
    except (ValueError, AttributeError):
        return {}
    by_id = {item.slot_id: item for item in slots}
    counts: dict[str, int] = {}
    for entry in entries:
        if isinstance(entry, dict):
            counts[str(entry.get("slot_id"))] = counts.get(str(entry.get("slot_id")), 0) + 1
    texts: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        slot_id = str(entry.get("slot_id"))
        if slot_id not in by_id or counts[slot_id] != 1:
            continue
        text = {field: entry.get(field) for field in SLOT_TEXT_FIELDS}
        if not all(isinstance(text[field], str) and text[field].strip() for field in SLOT_TEXT_FIELDS if field != "specific_examples"):
            continue
        examples = text["specific_examples"]
        if not isinstance(examples, list) or not all(isinstance(example, str) for example in examples):
            continue
        if text["difficulty"] not in ("easy", "moderate", "hard"):
            continue
        refs = {excerpt["ref"]: excerpt for excerpt in by_id[slot_id].excerpts}
        text["guideline_sources"] = _sources_for_refs([ref for ref in entry.get("source_refs") or [] if ref in refs], refs)
        if v2_enabled():
            # A ref from another slot (or an invented one) is a failed check, not silently dropped (design §5).
            text["_foreign_refs"] = [str(ref) for ref in entry.get("source_refs") or [] if ref not in refs]
        texts[slot_id] = text
    return texts


def generate_ai_item_texts(planned: list[Any], context: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Text for every planned item the AI may write, in one call: {slot_id: text}. No writable items: {} and no
    call at all. `context`: assessment, assessment_input, preferences, constraints."""
    slots = [item for item in planned if item.ai_writable]
    if not slots:
        return {}
    _require_ai()
    response = _create(**_slot_request(_slots_request_context(slots, context)))
    return parse_slot_texts(response.output_text, slots)


def _slot_rewrite_instructions() -> str:
    return """
Rewrite task:
- There is exactly ONE slot. Write new text for it, with a clearly different approach from replace_text (a different
  activity, food swap or routine), keeping the same factor, goal and barrier. Do not repeat replace_text's title,
  next_step or examples, and do not duplicate other_items_in_plan.
- If fix_these_problems is present, a previous version broke the rules listed there; make sure this one does not.
""".strip()


def generate_ai_slot_rewrite(
    item: Any,
    context: dict[str, Any],
    current: dict[str, Any],
    other_titles: list[str],
    feedback: list[str] | None = None,
) -> dict[str, Any] | None:
    """New text for one planned item (a quality rewrite or a patient's swap): its goal, barrier and also_covers stay
    as planned. Returns the text, or None when the AI's answer was unusable."""
    _require_ai()
    user_context = _slots_request_context([item], context)
    user_context["replace_text"] = {field: current.get(field) for field in ("title", "next_step", "specific_examples")}
    user_context["other_items_in_plan"] = other_titles
    if feedback:
        user_context["fix_these_problems"] = feedback
    response = _create(**_slot_request(user_context, _slot_rewrite_instructions()))
    return parse_slot_texts(response.output_text, [item]).get(item.slot_id)

# ---------- First steps only (V2 New plan with unchanged goals, action_plan_steps) ----------


def _system_prompt_steps() -> str:
    limit = word_limits()["next_step"]
    return f"""
You vary the first step of heart-health actions for general (non-clinician) users in Malaysia. The goals are already
decided and must not change. For each slot in `slots`, write one new next_step, using its slot_id.

Rules:
- next_step is one concrete thing to do this week that leads to the slot's goal, and is clearly different from
  current_step: another cue, place, time of day or way to prepare.
- Keep it short: one plain sentence of about 12 words with one idea. A step over {limit} words is rejected.
- Keep the goal's activity, amount and frequency exactly. Do not add any other number, duration or amount. If you
  name a weekday, use one of the goal's suggested_days. Never state a repeating schedule ("every day", "each
  weekend", "on weekdays", "twice"): the app already shows the goal's schedule.
- Cigarettes, alcohol and sweet, salty or fried food may only be cut down, skipped, delayed or swapped away from. Write
  swaps as "swap [the usual item] for [the healthier one]".
- Mention the goal's activity or food, so the step makes sense on its own. Every slot needs a different step.
- Fit user_preferences (time, readiness, barriers). Food must fit the diets (halal: no pork, lard or alcohol;
  vegetarian: no meat, poultry or fish). Prefer Malaysian foods and places. Avoid vague advice such as "eat healthy".
- Follow limits in every slot, whatever its pillar: if activity_allowed is false, ask for no physical activity; if light_activity_only is true, only easy
  walking or gentle stretching. Never give heart-rate numbers.
- Do not diagnose. Do not mention any medicine, supplement, salt substitute, symptom, test result or doctor's order.
Return only JSON matching the schema, with each slot_id once.
""".strip()


def first_steps_settings() -> dict[str, Any]:
    digest = hashlib.sha256(_system_prompt_steps().encode("utf-8")).hexdigest()[:12]
    return {"prompt_version": f"{STEPS_PROMPT_VERSION}+{digest}", "ai_model": action_plan_model()}


def _steps_schema() -> dict[str, Any]:
    entry = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"slot_id": {"type": "string", "enum": list(SLOT_IDS)}, "next_step": {"type": "string"}},
        "required": ["slot_id", "next_step"],
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {"items": {"type": "array", "items": entry, "minItems": 1, "maxItems": len(SLOT_IDS)}},
        "required": ["items"],
    }


def parse_first_steps(output_text: str, slot_ids: list[str]) -> tuple[dict[str, str], dict[str, str]]:
    """({slot_id: step}, {slot_id: why there is none}). Unknown ids are ignored; every copy of a repeated id is
    rejected; an entry may hold only slot_id and next_step."""
    try:
        entries = json.loads(output_text)["items"]
    except (ValueError, TypeError, KeyError):
        entries = None
    if not isinstance(entries, list):
        return {}, dict.fromkeys(slot_ids, "unreadable_response")
    by_id: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("slot_id"), str):
            by_id.setdefault(entry["slot_id"], []).append(entry)
    steps: dict[str, str] = {}
    failures: dict[str, str] = {}
    for slot_id in slot_ids:
        found = by_id.get(slot_id, [])
        if len(found) != 1:
            failures[slot_id] = "duplicate_id" if found else "missing"
        elif set(found[0]) != {"slot_id", "next_step"} or not isinstance(found[0]["next_step"], str) or not found[0]["next_step"].strip():
            failures[slot_id] = "invalid_entry"
        else:
            steps[slot_id] = found[0]["next_step"]
    return steps, failures


def generate_ai_first_steps(
    slots: list[dict[str, Any]], preferences: dict[str, Any] | None, constraints: Any
) -> tuple[dict[str, str], dict[str, str]]:
    """New first steps for the given goals in one request (see parse_first_steps). Call inside single_request().
    The message holds only what is built here: no ids, screening reasons or doctor's words. The caller leaves out any
    slot whose goal or step states a health measurement or condition (action_plan_steps.has_sensitive_content)."""
    _require_ai()
    context = {
        "user_preferences": _preferences_context(
            {key: value for key, value in (preferences or {}).items() if key in PREFERENCE_TEXT}
        ),
        "limits": {
            "activity_allowed": constraints.exercise.allowed,
            "light_activity_only": constraints.exercise.restricted,
            "max_minutes_per_session": constraints.exercise.max_minutes_per_session,
        },
        "slots": slots,
    }
    response = _create(
        model=action_plan_model(),
        **_sampling(),
        max_output_tokens=STEPS_MAX_OUTPUT_TOKENS,
        input=[
            {"role": "system", "content": _system_prompt_steps()},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        ],
        text={"format": {"type": "json_schema", "name": "first_steps", "schema": _steps_schema(), "strict": True}},
    )
    return parse_first_steps(response.output_text, [slot["slot_id"] for slot in slots])
