"""Cross-check only records already scoped to the selected incident."""


from .publication import publication_issue


def check(store, supported):
    issues = []

    def flag(kind, claim, need, ids):
        issues.append(dict(kind=kind, claim=claim, verify=need, evidence_ids=sorted(set(ids))))

    run, metrics, manifest = (store.first(k) for k in ("run", "metrics", "manifest"))
    steps = {s["component"]: s["status"] for s in run.get("steps", [])}
    if run.get("status") == "SUCCESS" and "FAILED" in steps.values():
        flag("status", "Run succeeded despite a failed step", "Check scheduler retries", store.refs("run"))
    source = store.first("source")
    if ("columns" in source and "actual_columns" in metrics
            and set(source["columns"]) != set(metrics["actual_columns"])):
        flag("schema", "Input columns disagree with the measured schema",
             "Verify file identity and schema collection time", store.refs("source", "metrics"))
    if ("rows" in source and "input_rows" in metrics and source["rows"] != metrics["input_rows"]):
        flag("input_count", "Input count disagrees with the delivered file",
             "Verify file identity and row counting", store.refs("source", "metrics"))
    for event in store.trace:
        if event.get("event") == "tool_call" and event.get("status") in {"truncated", "oversized", "unreadable", "blocked"}:
            flag("incomplete", f"{event['tool']} returned incomplete evidence",
                 "Obtain a complete, bounded incident export", event.get("evidence_ids", []))
    alerts = store.data("alerts")
    if metrics.get("fresh") and alerts and all(a.get("metric") == "revenue_drop" for a in alerts):
        issue = publication_issue(store)
        if issue:
            flag("publication", issue, "Verify source and output from the same batch",
                 store.refs("source", "report", "metrics", "manifest", "run"))
    deliveries = {}
    for row in store.retrieved.get("logs", []):
        data = row["data"]
        node = data.get("component")
        if data.get("event") == "delivery_status" and "file_present" in data:
            deliveries.setdefault(node, {})[data["file_present"]] = row["id"]
        if (data.get("event"), steps.get(node)) in (("failed", "SUCCESS"), ("completed", "FAILED")):
            flag("status", f"{node} log disagrees with its recorded step status",
                 "Verify attempt IDs and final status", [row["id"]] + store.refs("run"))
    for node, values in deliveries.items():
        if len(values) > 1 or (False in values and store.first("source")):
            flag("delivery", f"Conflicting delivery evidence for {node or 'source'}",
                 "Verify delivery timestamps and file identity", list(values.values()) + store.refs("source"))
    expected, actual = manifest.get("expected_rows"), metrics.get("report_rows")
    if run.get("status") == "SUCCESS":
        if metrics.get("fresh") is False:
            flag("freshness", "Scheduler succeeded but the output is stale",
                 "Check publication and commit history", store.refs("run", "metrics"))
        if (isinstance(expected, int) and isinstance(actual, int) and expected != actual
                and store.first("config").get("sla", {}).get("record_count_must_match_source_manifest")
                and store.first("source").get("rows") != actual):
            flag("count", f"Successful run reported {actual} rows against {expected} required",
                 "Compare input counts with warehouse commits", store.refs("run","metrics","manifest","config"))
    readings = {}
    for row in store.retrieved.get("observations", []):
        data = row["data"]
        comp = data.get("comparison")
        if comp and data.get("timestamp"):
            key = (data.get("component"), data["timestamp"], comp["attribute"])
            values = readings.setdefault(key, {})
            values[(comp["expected"], comp["actual"])] = row["id"]
    for (node, _, field), values in readings.items():
        if len(values) > 1:
            flag("measurement", f"Simultaneous readings disagree for {node} / {field}",
                 "Verify measurement provenance and units", values.values())
    if len(supported) > 1:
        flag("alternatives", "Multiple supported explanations remain: " +
             " | ".join(h["cause"] for h in supported),
             "Separate concurrent faults and establish which caused the signal",
             [eid for h in supported for eid in h["evidence_ids"]])
    return issues
