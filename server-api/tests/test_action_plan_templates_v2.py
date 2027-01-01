"""Commit 3b (ACTION_PLAN_V2_ENABLED): short grounded templates, the evidence mapping and the number inventory.

Design: docs/action-plan-generator-architecture.md §4.3, §5, §7.2 and the 3b row of §6. Every check runs over all
template variants in tests/template_grid.py (fictional patients, preferences, barriers and doctor limits).
"""

import hashlib
import json
import os
import re
from pathlib import Path

import pytest
import yaml

from app.services import action_plan_evidence as evidence, action_plan_fallback_service as fallback
from app.services.action_plan_constraints import rules
from app.services.action_plan_factors import personal_terms
from app.services.action_plan_grounding import claims
from app.services.action_plan_lifestyle import TOPICS
from app.services.action_plan_quality import TEXT_FIELDS, review_against_constraints
from app.services.action_plan_usefulness import _words, check_personal_value
from app.services.guideline_sources import MALAYSIAN_SOURCE_IDS
from tests import template_grid

INDEX = Path(__file__).resolve().parents[1] / "app" / "knowledge" / "index" / "guideline_chunks.json"
INVENTORY = Path(__file__).resolve().parent / "template_quantities.yaml"
NOT_IN_CORPUS = {"tobacco_2016", "mdg_2020"}
FIXED_KEYS = {"activity_safety", "bp_urgent", "general", "missing_inputs", "high_risk"}


def _with_v2(build):
    previous = os.environ.get("ACTION_PLAN_V2_ENABLED")
    os.environ["ACTION_PLAN_V2_ENABLED"] = "true"
    try:
        return build()
    finally:
        if previous is None:
            os.environ.pop("ACTION_PLAN_V2_ENABLED")
        else:
            os.environ["ACTION_PLAN_V2_ENABLED"] = previous


@pytest.fixture(scope="module")
def rendered():
    """Every distinct rendered V2 template variant: (label, item, inputs, assessment, limits)."""
    return _with_v2(lambda: list(template_grid.rendered()))


@pytest.fixture(scope="module")
def composed():
    """Every composed V2 template plan's items, with its scenario (for plan-level checks)."""
    return _with_v2(lambda: [
        (label, assessment, inputs, prefs, limits, fallback.compose_template_items(assessment, inputs, prefs, limits))
        for label, assessment, inputs, prefs, limits in template_grid.scenarios()
    ])


def key_of(item: dict) -> str:
    return f"{item.get('factor_key')}:{item.get('pillar')}"


# ---------- word budget (§4.3) ----------


def test_v2_every_template_field_is_within_its_word_limit(rendered):
    limits = rules()["usefulness"]["word_limits"]
    over = set()
    for label, item, *_ in rendered:
        for field, limit in limits.items():
            if field == "summary":
                continue
            values = item.get("specific_examples") or [] if field == "specific_examples" else [item.get(field)]
            over |= {(key_of(item), field, value) for value in values if value and _words(value) > limit}
    assert not over, sorted(over)[:5]


def test_v2_plan_summaries_are_within_the_limit(composed):
    limit = rules()["usefulness"]["word_limits"]["summary"]
    summaries = {fallback._summary(items) for *_, items in composed} | {fallback.urgent_review_plan({"systolic_bp": 212})["summary"]}
    assert all(_words(summary) <= limit for summary in summaries), [s for s in summaries if _words(s) > limit]


def test_v2_patient_barriers_are_kept_and_safety_tips_are_never_dropped(composed):
    for label, assessment, inputs, prefs, limits, items in composed:
        tagged = {barrier for item in items for barrier in item.get("helps_with") or []}
        assert set(prefs["main_barriers"]) <= tagged, label
    restricted = [item for *_, items in composed for item in items if item["title"] == "Take easy short walks"]
    assert restricted and all(item["barrier_plan"].startswith("If you feel unwell") for item in restricted)


# ---------- evidence mapping (§5) ----------


@pytest.fixture(scope="module")
def chunks():
    if not INDEX.exists():
        pytest.skip("needs the real guideline index, which is not in Git (scripts/build_guideline_index.py)")
    return {chunk["id"]: chunk for chunk in json.loads(INDEX.read_text(encoding="utf-8"))["chunks"]}


def test_every_evidence_entry_matches_its_index_chunk(chunks):
    valid_keys = {f"{key}:{pillar}" for key, pillar in template_grid.template_keys()}
    for claim_id, claim in evidence.evidence()["claims"].items():
        chunk = chunks.get(claim["chunk_id"])
        assert chunk is not None, claim_id
        assert claim["source_id"] in MALAYSIAN_SOURCE_IDS and claim["source_id"] not in NOT_IN_CORPUS, claim_id
        assert chunk["source_id"] == claim["source_id"] and int(chunk["page"]) == claim["page"], claim_id
        assert hashlib.sha256(chunk["text"].encode("utf-8")).hexdigest()[:16] == claim["digest"], f"{claim_id}: index text changed"
        number = re.match(r"(Table [\w-]+|[\d.]+)", claim["section"])[1]
        # A table's name can be printed under it, in a later passage of the same page.
        label = chunks.get(claim.get("label_chunk_id"))
        assert chunk["section"].startswith(number) or number in chunk["text"][:120] or (label and label["page"] == chunk["page"] and number in label["text"]), claim_id
        assert claim["status"] in {"pdf", "index", "verify"} and claim["claim"].strip(), claim_id
        assert set(claim["templates"]) <= valid_keys, (claim_id, set(claim["templates"]) - valid_keys)


def test_every_template_citation_has_an_evidence_entry():
    cited = {name: value for name, value in vars(fallback).items() if name.endswith("_SOURCE") and isinstance(value, dict)}
    assert cited
    assert [name for name, source in cited.items() if evidence.claim_for(source) is None] == []


def test_v2_templates_only_cite_accepted_claims_approved_for_their_card(rendered):
    for label, item, inputs, *_ in rendered:
        for source in item.get("guideline_sources") or []:
            claim_id, claim = evidence.claim_for(source)
            assert claim["status"] in evidence.ACCEPTED, (label, key_of(item), claim_id)
            assert key_of(item) in claim["templates"], (label, key_of(item), claim_id)


@pytest.mark.parametrize("card,guideline", [
    ("cholesterol:diet", "Dyslipidaemia"), ("glucose:diet", "Dyslipidaemia"), ("smoking:habits", "CVD Prevention"), ("activity:exercise", "CVD Prevention"), ("weight:diet", "CVD Prevention"), ("blood_pressure:diet", "Hypertension"),
])
def test_v2_a_card_cites_the_guideline_on_its_own_subject(card, guideline, rendered):
    cited = [[source["source_name"] for source in item["guideline_sources"]] for _, item, *_ in rendered if key_of(item) == card and item.get("source") != "doctor"]
    assert cited and all(any(guideline in name for name in names) for names in cited), cited[:3]
    if card == "cholesterol:diet":
        assert not any("Hypertension" in name for names in cited for name in names)


def test_v2_follow_up_timing_is_cited_only_at_or_above_140_90(rendered):
    timing = fallback.FOLLOW_UP_SOURCE
    for label, item, inputs, *_ in rendered:
        if timing in (item.get("guideline_sources") or []):
            assert (inputs.get("systolic_bp") or 0) >= 140 or (inputs.get("diastolic_bp") or 0) >= 90, label
    elevated = [item for label, item, *_ in rendered if label.startswith("elevated/") and key_of(item) == "blood_pressure:habits"]
    assert elevated and all(timing not in item["guideline_sources"] for item in elevated)


def test_v2_unverified_or_mismatched_citations_are_not_shown(rendered):
    shown = {(key_of(item), evidence.claim_for(source)[0]) for _, item, *_ in rendered for source in item.get("guideline_sources") or []}
    assert not any(claim in {"sleep_duration", "risk_screening"} for _, claim in shown)
    assert ("activity_safety:habits", "bp_follow_up_timing") not in shown


# ---------- grounded text (§4.3) ----------


def test_v2_factor_reasons_state_the_patients_own_value(rendered):
    missing = []
    for label, item, inputs, assessment, _ in rendered:
        key = item.get("factor_key")
        if key in TOPICS or key in FIXED_KEYS or item.get("title") == "Take easy short walks":
            continue
        result, _ = check_personal_value(item, personal_terms(key, assessment, inputs))
        if result == "fail":
            missing.append((label, key_of(item), item["reason"][:60]))
    assert not missing, missing[:5]


def test_v2_weight_reason_promises_no_personal_bp_effect(rendered):
    reasons = {item["reason"] for _, item, *_ in rendered if key_of(item) == "weight:diet"}
    assert reasons and not any("mmhg" in reason.lower() for reason in reasons)


def test_v2_sitting_break_interval_is_never_capped(rendered):
    interval = int(rules()["lifestyle"]["sitting"]["break_every_minutes"])
    steps = {item["next_step"] for _, item, *_ in rendered if item.get("title") == "Break up long sitting"}
    assert steps and all(f"every {interval} minutes" in step for step in steps)


# ---------- number inventory (§7.2) ----------


def test_v2_every_rendered_quantity_is_in_the_independent_inventory(rendered):
    expected = yaml.safe_load(INVENTORY.read_text(encoding="utf-8"))
    unknown = set()
    for label, item, *_ in rendered:
        allowed = expected.get(key_of(item), {})
        found = {f"sessions {item.get('sessions_per_week')}"}
        for field in (*TEXT_FIELDS, "factor"):
            found |= {f"{q.unit or '?'} {q.value}" for q, kind in claims(item.get(field) or "") if kind != "patient"}
        for example in item.get("specific_examples") or []:
            found |= {f"{q.unit or '?'} {q.value}" for q, kind in claims(example) if kind != "patient"}
        unknown |= {(key_of(item), value) for value in found if value not in allowed}
    assert not unknown, sorted(unknown)


def test_inventory_entries_say_where_each_value_comes_from():
    expected = yaml.safe_load(INVENTORY.read_text(encoding="utf-8"))
    for key, values in expected.items():
        for value, basis in values.items():
            assert re.match(r"(guideline|rules|product): \S", basis), (key, value)
            if basis.startswith("guideline:"):
                claim_id = basis.split(":", 1)[1].split()[0]
                assert claim_id in evidence.evidence()["claims"] or claim_id.startswith("strength"), (key, value)


# ---------- plan-level properties ----------


def test_v2_finalising_any_template_plan_twice_changes_nothing(composed):
    def again(assessment, inputs, prefs, limits, items):
        return fallback.finalise_items([dict(item) for item in items], assessment, inputs, prefs, limits)

    changed = [label for label, assessment, inputs, prefs, limits, items in composed
               if _with_v2(lambda: again(assessment, inputs, prefs, limits, items)) != items]
    assert not changed, changed[:3]


def test_v2_composed_template_plans_pass_the_constraint_checks(composed):
    failures = []
    for label, assessment, inputs, prefs, limits, items in composed:
        for item in items:
            issues = _with_v2(lambda: review_against_constraints(item, limits, rules()))
            failures += [(label, key_of(item), issue.code) for issue in issues]
    assert not failures, failures[:5]


def test_v2_plan_metadata_records_the_claim_behind_each_citation(client, patient, monkeypatch):
    from tests.conftest import generate

    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "true")
    plan = generate(client)
    audit = plan["generation_metadata"]["evidence"]
    assert audit["version"] == evidence.evidence()["version"] and len(audit["items"]) == len(plan["items"])
    for item, claim_ids in zip(plan["items"], audit["items"]):
        assert claim_ids == evidence.claim_ids(item["guideline_sources"])
        assert all(evidence.evidence()["claims"][claim_id]["status"] in evidence.ACCEPTED for claim_id in claim_ids)


def test_flag_off_templates_keep_their_original_text(monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "false")
    assessment, inputs = template_grid._assessment("moderate"), template_grid.PATIENTS["moderate"][1]
    prefs = template_grid.PREFERENCES[0]
    bp = fallback.fallback_item_for("blood_pressure", "habits", assessment, inputs, prefs)
    weight = fallback.fallback_item_for("weight", "diet", assessment, inputs, prefs)
    assert bp["barrier_plan"].startswith("No home monitor? Use the free BP machine") and "1 mmHg" in weight["reason"]
    assert fallback.FOLLOW_UP_SOURCE in fallback.fallback_item_for("activity_safety", "habits", assessment, inputs, prefs)["guideline_sources"]
