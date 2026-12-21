"""V2 obligation packing. No model, retrieval or persistence calls."""


class ActionPlanConflict(ValueError):
    pass


CONFLICT = "We could not safely build a plan with these instructions. Please contact your care team."
CHECKLIST = {
    "activity_safety": "Ask your doctor which activities are safe for you",
    "blood_pressure": "Log home BP readings to bring to your visit",
    "smoking": "Ask the clinic for help quitting smoking",
    "alcohol": "Ask for help planning alcohol-free days",
}
DIET = {
    "blood_pressure": "Ask for less salt with your meal",
    "glucose": "Choose an unsweetened drink with your meal",
    "cholesterol": "Choose a fibre-rich whole grain with your meal",
    "weight": "Choose a smaller portion with your meal",
}


def same_encounter(inputs):
    return (inputs.get("systolic_bp") or 0) >= 210 or (inputs.get("diastolic_bp") or 0) >= 120


def urgent_plan():
    from app.models import ActionPlanItemPayload
    from app.services.action_plan_fallback_service import DISCLAIMER, FOLLOW_UP_SOURCE

    item = ActionPlanItemPayload(
        title="Seek urgent medical review now", priority="high", difficulty="moderate",
        factor="Blood pressure", factor_key="bp_urgent", pillar="habits", source="template",
        template_id="bp_same_encounter", reason="Your reported blood pressure needs urgent medical review.",
        timeframe="Now", next_step="Seek medical care now. Ask for a repeat blood pressure check during this same visit.",
        barrier_plan="If you need help getting care, ask someone nearby for help now.",
        measure="Urgent review completed", specific_examples=[], target="Urgent blood pressure review",
        sessions_per_week=1, suggested_days=[], guideline_sources=[FOLLOW_UP_SOURCE],
    )
    return dict(title=item.title, summary="Get medical help now for your blood pressure.",
                items=[item.model_dump()], disclaimer=DISCLAIMER)


def allocate(items, rank, required, included, pillars, cap, top_up, drivers):
    """Reserve mandatory roles before optional variety. Keep every lock or fail."""
    selected = [dict(i) for i in items if i.get("locked") and i["pillar"] in pillars]
    pool = sorted((dict(i) for i in items if not i.get("locked") and i["pillar"] in pillars),
                  key=lambda i: rank.get(i["factor_key"], len(rank)))

    def find(key, pillar=None):
        return next((i for i in selected if i["factor_key"] == key and
                     (pillar is None or i["pillar"] == pillar)), None)

    def take(key, pillar=None):
        if find(key, pillar) is not None:
            return
        candidate = next((i for i in pool if i["factor_key"] == key and
                          (pillar is None or i["pillar"] == pillar)), None)
        if not candidate:
            raise ActionPlanConflict(CONFLICT)
        selected.append(candidate)

    for key in required:
        take(key, "habits")
    for key in included:
        take(key)
    for pillar in pillars:
        if not any(i["pillar"] == pillar for i in selected):
            candidate = next((i for i in pool if i["pillar"] == pillar), None) or top_up(pillar)
            if not candidate:
                raise ActionPlanConflict(CONFLICT)
            selected.append(candidate)

    def embed(host, key, phrase, tag=True):
        if not host or host.get("locked"):
            return False
        keys = list(host.get("also_covers") or [])
        if tag and key not in keys:
            if len(keys) >= 2:
                return False
            keys.append(key)
        examples = list(host["specific_examples"])
        if phrase in examples:
            examples.remove(phrase)
        host["specific_examples"] = [phrase, *examples][:4]
        host["also_covers"] = keys
        return True

    visit = find("high_risk", "habits")
    for key in ("activity_safety", "smoking", "blood_pressure"):
        if len(selected) <= cap:
            break
        duty = find(key, "habits")
        if not duty or duty.get("locked") or key in included:
            continue
        host = visit or (find("blood_pressure", "habits") if key != "blood_pressure" else None)
        if host and host is not duty and embed(host, key, CHECKLIST[key], key == "smoking"):
            selected.remove(duty)
    if len(selected) > cap:
        raise ActionPlanConflict(CONFLICT)

    for item in pool if cap > 3 else []:
        if len(selected) >= cap:
            break
        if not find(item["factor_key"], item["pillar"]) and not (
            item["factor_key"] in required and item["pillar"] == "habits"
        ):
            selected.append(item)

    for key in drivers:
        if find(key) or any(key in (i.get("also_covers") or []) for i in selected):
            continue
        if key == "alcohol":
            host = find("smoking", "habits") or visit
            embed(host, key, CHECKLIST[key] if host is visit else "Plan an alcohol-free day around a smoking trigger")
        elif key in DIET:
            for host in selected:
                if host["pillar"] == "diet" and embed(host, key, DIET[key]):
                    break
        elif key == "activity":
            embed(find("weight", "exercise"), key, "Plan a walk after a meal")
    for item in selected:
        examples = item.get("specific_examples", [])
        if not item.get("locked") and CHECKLIST["activity_safety"] in examples:
            item["specific_examples"] = sorted(examples, key=lambda x: x != CHECKLIST["activity_safety"])
    def priority(item):
        return min(rank.get(k, len(rank)) for k in [item["factor_key"], *(item.get("also_covers") or [])])

    return sorted(selected, key=priority)
