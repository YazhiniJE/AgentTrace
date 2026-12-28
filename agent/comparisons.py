"""Typed tests bind a proposed relation to exact, already visible operands.

Build choices from available data types only. Never consult a verdict, a
scenario label or the result of a comparison when offering a test.
"""
from .grounding import norm

# The provider judges operational health separately from a business signal.
# No inference from the selected hypothesis or the independent detector.
PLATFORM_STATES = {
    "healthy_and_reconciled": "technical_false_alarm",
    "technical_failure": "real_incident",
    "unknown": "insufficient_evidence",
}


def service_tests(store, visible):
    from .telemetry import SIGNALS
    from .measurements import REJECTIONS
    tests = {}
    for row in store.retrieved.get("observations", []):
        data = row["data"]
        comp = data.get("component")
        c = data.get("comparison", {})
        name = c.get("attribute")
        domain, fields = SIGNALS.get(data.get("source_kind"), (None, ""))
        if not comp or name not in REJECTIONS or name not in fields.split():
            continue
        logs = [r["id"] for r in store.retrieved.get("logs", [])
                if r["data"].get("component") == comp and "error_type" in r["data"]]
        ids = [row["id"], *logs, *store.refs("run","config")]
        if not logs or not set(ids) <= visible or len(tests) >= 4:
            continue
        statement = f"{comp} failed because {REJECTIONS[name][1]}"
        tests[f"check_{len(tests)}"] = dict(statement=statement, domain=domain, evidence_ids=ids,
            causal_chain=[dict(claim=statement,evidence_ids=[row["id"],*logs]),
                          dict(claim=f"{comp} failed",evidence_ids=store.refs("run"))])
    if tests:
        tests["healthy"] = dict(statement="All tasks completed successfully", domain="unknown",
                                evidence_ids=store.refs("run"), causal_chain=[])
    return tests


def comparisons(store, visible):
    if not all(store.first(k) for k in ("source", "manifest", "metrics", "run")):
        return service_tests(store, visible)
    tests = {}

    def add(key, statement, domain, first, left, outcome, right):
        refs = list(dict.fromkeys(left + right))
        if left and right and set(refs) <= visible:
            tests[key] = dict(statement=statement, domain=domain, evidence_ids=refs,
                              causal_chain=[dict(claim=first, evidence_ids=left),
                                            dict(claim=outcome, evidence_ids=right)])

    refs = store.refs
    source, manifest, metrics = (store.first(k) for k in ("source","manifest","metrics"))
    if "rows" in source and "expected_rows" in manifest:
        add("input_count", "Source count mismatch", "quality", "Source count mismatch",
            refs("source","manifest"), "Fresh report matches source", refs("source","metrics","run"))
        add("row_loss", "Pipeline lost records", "pipeline", "Fewer output than input rows",
            refs("source","metrics"), "Output is incomplete", refs("run","manifest"))
    if "source_revenue" in manifest and "previous_revenue" in metrics:
        add("source_decline", "Source revenue declined", "quality", "Source revenue declined",
            refs("manifest","metrics"), "Fresh report matches source", refs("source","metrics","run"))
    add("delivery", "Missing source delivery", "pipeline", "Source file missing",
        refs("source"), "Input unavailable", refs("run"))
    if store.first("config").get("expected_schema") and "columns" in source:
        # Include all step events, without selecting a failure or a component.
        logs = [r["id"] for r in store.retrieved.get("logs", [])
                if r["id"] in visible and r["data"].get("event") in ("failed","started","completed")]
        add("columns", "Schema mismatch", "schema", "Required columns missing",
            refs("config","source"), "{component} failed", refs("run") + logs)
    if source.get("constraints_evaluated"):
        add("constraints", "Constraint violation", "quality", "Constraint violation",
            refs("source","config"), "{component} failed", refs("run","logs"))
    return tests


def operands(store, tests):
    """Project raw comparisons side by side, without verdicts or ranking."""
    source, manifest, metrics = (store.first(k) for k in ("source","manifest","metrics"))
    data = {}
    if "healthy" in tests:
        data["service_events"] = [
            {k: r["data"][k] for k in ("component","event","error_type","measured","limit_value","comparison")
             if k in r["data"]} for kind in ("logs","observations") for r in store.retrieved.get(kind, [])
             if any(r["id"] in t["evidence_ids"] for t in tests.values())]
    if "columns" in tests:
        expected = store.first("config")["expected_schema"]
        present = source["columns"]
        # Link the stage declaring the contract to its execution record.
        # Do this for every declaring stage, regardless of outcome.
        steps = store.first("run").get("steps", [])
        allowed = set(tests["columns"]["evidence_ids"])
        stages = []
        for row in store.retrieved.get("logs", []):
            event = row["data"]
            if row["id"] not in allowed or event.get("expected_columns") != expected:
                continue
            for step in steps:
                if step["component"] == event.get("component"):
                    stages.append(dict(step, declaration=row["id"]))
        data["contract_stages"] = stages
        data["columns"] = dict(expected_only=sorted(set(expected)-set(present)),
                               delivered_only=sorted(set(present)-set(expected)))
    if "constraints" in tests:
        data["constraints"] = source["contract_violations"]
    if "input_count" in tests:
        data["rows"] = dict(expected=manifest["expected_rows"], delivered=source["rows"],
                            published=metrics.get("report_rows"))
    if "source_decline" in tests:
        data["values"] = dict(previous=metrics["previous_revenue"], source=manifest["source_revenue"],
                              published=metrics.get("report_revenue"))
    data["execution"] = dict(status=store.first("run").get("status"), fresh=metrics.get("fresh"),
                             steps=store.first("run").get("steps"))
    return data


def decoding(fmt, stage, tests, candidates, components):
    """Keep the legacy wire format for unstructured investigations."""
    props = fmt["json_schema"]["schema"]["properties"]
    name = "hypotheses" if stage == "diagnostician" else "assessments"
    rows = props[name]
    item = rows["items"]
    fields = item["properties"]
    fields.pop("evidence_ids")
    fields["test"] = {"enum": [*tests, "other"]}
    if stage == "diagnostician":
        fields["id"] = {"enum": ["H1","H2","H3","H4"]}
        # A named test is itself the complete proposition. A separate, optional
        # free-text proposal cannot silently modify its meaning.
        del fields["statement"]
        props["novel_hypothesis"] = {"type":["string","null"]}
        rows.update(minItems=2, maxItems=min(4,len(tests)) if 'healthy' in tests else 4)
        item["required"] = ["id","test"]
    else:
        ids = [h["id"] for h in candidates]
        fields["id"] = {"enum": ids}
        fields.pop("status")
        # Emit the ID and test before judging it.
        fields["vote"] = {"enum":["supported","weakened","open","ruled_out"]}
        fields["reason"] = fields.pop("reason")
        item["required"] = list(fields)
        rows.update(minItems=len(ids), maxItems=len(ids))
        for key in ("failure_domain","root_cause","causal_chain"):
            del props[key]
        # A single primary vote replaces two independently generated choices.
        del props["selected_hypothesis"]
        props["first_affected_component"] = {"enum":[*sorted(components),None]}
        del props["decision"]
        props["platform_state"] = {"enum": list(PLATFORM_STATES)}
    fmt["json_schema"]["schema"]["required"] = [p for p in props if p != "novel_hypothesis"]
    return fmt


def bind(raw, tests, candidates=None):
    """Expand an explicit test reference. Never augment a free-text citation."""
    name = "hypotheses" if candidates is None else "assessments"
    items = raw[name]
    if not any("test" in x for x in items):
        return raw
    if candidates is not None and any("vote" in x for x in items):
        # Explicit voting protocol. Preserve legacy selections verbatim.
        if "selected_hypothesis" in raw or any("status" in x or "vote" not in x for x in items):
            return None
        votes = [x.get("id") for x in items if x["vote"] == "supported"]
        raw = dict(raw, selected_hypothesis=votes[0] if len(votes) == 1 else None)
        items = [dict(x, status=x["vote"]) for x in items]
    by_id = {h["id"]: h for h in candidates or []}
    expanded = []
    for item in items:
        key = item.get("test")
        test = tests.get(key) if isinstance(key,str) else None
        if "evidence_ids" in item or not isinstance(item.get("id"), str):
            return None
        if key == "other":
            if candidates is not None and item.get("status") != "open":
                return None
            if candidates is None:
                statement = raw.get("novel_hypothesis")
                if not isinstance(statement, str) or not statement.strip():
                    return None
                expanded.append(dict(id=item["id"], statement=statement, evidence_ids=[]))
            else:
                expanded.append(dict(item, evidence_ids=[]))
            continue
        if not test:
            return None
        if candidates is None:
            if "statement" in item and norm(str(item["statement"])) != norm(test["statement"]):
                return None
            expanded.append(dict(id=item["id"], statement=test["statement"], evidence_ids=test["evidence_ids"]))
        else:
            h = by_id.get(item["id"])
            if not h or norm(h["hypothesis"]) != norm(test["statement"]):
                return None
            expanded.append(dict(item, evidence_ids=test["evidence_ids"]))
    if candidates is None:
        return dict(raw, hypotheses=expanded)
    if any(k in raw for k in ("root_cause","failure_domain","causal_chain")):
        return None
    if "platform_state" in raw:
        state = raw["platform_state"]
        if not isinstance(state, str) or state not in PLATFORM_STATES or "decision" in raw:
            return None
        raw = dict(raw, decision=PLATFORM_STATES[state])
    selection = raw.get("selected_hypothesis")
    chosen = next((x for x in items if x["id"] == selection), {})
    test = tests.get(chosen.get("test"), {})
    component = raw.get("first_affected_component")
    chain = [dict(s, claim=s["claim"].replace("{component}", str(component)))
             for s in test.get("causal_chain", [])]
    return dict(raw, assessments=expanded, root_cause=test.get("statement",""),
                failure_domain=test.get("domain","unknown"), causal_chain=chain,
                missing_evidence=raw.get("missing_evidence", []))


def contract_format(fmt, required=None):
    """Ask for independently checkable observations before the votes."""
    schema = fmt["json_schema"]["schema"]
    props = schema["properties"]
    del props["platform_state"]
    schema["properties"] = {
        "execution_status": {"enum": ["FAILED", "SUCCESS", "UNKNOWN"]},
        "missing_required_field": {"enum": [*(required or []), None]},
        **props,
    }
    if required is None:
        del schema["properties"]["missing_required_field"]
    schema["required"] = list(schema["properties"])


def contract_ballot(raw, inputs):
    """Reject inconsistent ballots. Never change a vote to fit the evidence."""
    states = {"FAILED": "technical_failure", "SUCCESS": "healthy_and_reconciled", "UNKNOWN": "unknown"}
    status = raw.get("execution_status")
    if (not isinstance(status, str) or status not in states or status != inputs["execution"]["status"]
            or "platform_state" in raw or "decision" in raw):
        return None
    if "columns" in inputs:
        absent = inputs["columns"]["expected_only"]
        if "missing_required_field" not in raw or raw["missing_required_field"] not in (absent or [None]):
            return None
    if status == "SUCCESS":
        rows = inputs.get("rows", {})
        values = inputs.get("values", {})
        if (inputs["execution"]["fresh"] and rows
                and all(type(rows.get(k)) is int for k in ("expected", "delivered", "published"))
                and not rows["expected"] == rows["delivered"] == rows["published"]):
            return dict(raw, platform_state="technical_failure")
        if not (inputs["execution"]["fresh"] and rows and rows["expected"] == rows["delivered"] == rows["published"]
                and values and values["published"] == values["source"]):
            return None
    return dict(raw, platform_state=states[status])
