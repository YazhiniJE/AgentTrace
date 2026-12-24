"""Offline contract proposals and non-mutating, per-response validation."""
from copy import deepcopy

from agent.llm_graph import PLAYBOOKS
from benchmarks.report import conforms
from .run import parse, schema

IDS = ("H1", "H2", "H3", "H4")
STATUSES = ("supported", "weakened", "open")
DECISIONS = ("real_incident", "technical_false_alarm", "insufficient_evidence")


def proposed(phase, payload, *, bind_ids=False):
    """A fresh draft for offline evaluation only. No production schema edits."""
    draft = deepcopy(schema(phase))
    props = draft["properties"]
    if phase == "revision":
        props["decision"] = {"enum": list(DECISIONS)}
        props["failure_domain"] = {"enum": list(PLAYBOOKS)}
        props["assessments"]["items"]["properties"]["status"] = {"enum": list(STATUSES)}
    if bind_ids:
        visible = list(dict.fromkeys(e["id"] for e in payload["retrieved_evidence"]))
        candidates = {h["id"] for h in payload["candidate_hypotheses"]}
        allowed = [i for i in IDS if i in candidates] if phase == "revision" else list(IDS)
        if not visible or not allowed:
            raise ValueError("Cannot bind an empty set of IDs")
        field = "assessments" if phase == "revision" else "hypotheses"
        props[field]["items"]["properties"]["id"] = {"enum": allowed}
        if phase == "revision":
            props["selected_hypothesis"] = {"enum": allowed + [None]}
        for name in (field, "causal_chain"):
            if name in props:
                props[name]["items"]["properties"]["evidence_ids"]["items"] = {"enum": visible}
    return draft


def validate(raw, phase, payload):
    result = {"json": False, "shape": False, "enums": False, "bound": False,
              "accepted": False, "issues": []}
    issues = result["issues"]
    try:
        obj = parse(raw)
    except (ValueError, TypeError):
        issues.append("invalid_or_ambiguous_json")
        return result
    result["json"] = True
    result["shape"] = conforms(obj, schema(phase))
    if not result["shape"]:
        issues.append("production_shape")
        return result
    result["enums"] = conforms(obj, proposed(phase, payload))
    try:
        bound = proposed(phase, payload, bind_ids=True)
    except ValueError:
        issues.append("empty_id_scope")
        return result
    result["bound"] = conforms(obj, bound)
    initial = phase == "initial"
    field = "hypotheses" if initial else "assessments"
    items = obj[field]
    ids = [i["id"] for i in items]
    visible = {e["id"] for e in payload["retrieved_evidence"]}
    if len(ids) != len(set(ids)):
        issues.append("duplicate_id")
    if initial:
        if not 2 <= len(ids) <= 4:
            issues.append("hypothesis_count")
        if any(not h["statement"].strip() for h in items):
            issues.append("blank_statement")
    else:
        supplied = [h["id"] for h in payload["candidate_hypotheses"]]
        if len(set(supplied)) != len(supplied) or any(h not in IDS for h in supplied):
            issues.append("invalid_candidate_ids")
        if set(ids) != set(supplied):
            issues.append("assessment_coverage")
        if obj["decision"] not in DECISIONS:
            issues.append("decision")
        if obj["failure_domain"] not in PLAYBOOKS:
            issues.append("failure_domain")
        if any(i["status"] not in STATUSES for i in items):
            issues.append("status")
        chosen = obj["selected_hypothesis"]
        supported = [i["id"] for i in items if i["status"] == "supported"]
        if chosen is not None:
            if chosen not in IDS or chosen not in supplied:
                issues.append("invalid_selection")
            if supported != [chosen]:
                issues.append("selection_not_uniquely_supported")
    for name in (field, "causal_chain"):
        for index, item in enumerate(obj.get(name, [])):
            path = f"{name}[{index}]"
            if "id" in item and item["id"] not in IDS:
                issues.append(path + ".invalid_id")
            refs = item["evidence_ids"]
            if set(refs) - visible:
                issues.append(path + ".unknown_reference")
            if len(refs) != len(set(refs)):
                issues.append(path + ".duplicate_reference")
            if not refs and (name == "causal_chain" or item.get("status") in ("supported", "weakened")):
                issues.append(path + ".missing_reference")
            if name == "causal_chain" and not item["claim"].strip():
                issues.append(path + ".blank_claim")
    result["accepted"] = result["bound"] and not issues
    return result
