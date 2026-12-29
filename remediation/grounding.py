"""Cross-check remediation evidence against the scoped diagnosis."""


def check_query_shape(report, snapshots):
    """A single-table filter cannot substantiate a claimed join failure."""
    diagnosis = report["diagnosis"]
    refs = diagnosis["evidence_ids"]
    for row in report["evidence"]:
        metric = row["data"].get("comparison", {}).get("attribute")
        if row["id"] not in refs or metric not in ("joined_rows", "filtered_rows"):
            continue
        for snapshot in snapshots:
            data = snapshot["data"]
            if data["language"] != "sql":
                continue
            try:
                import sqlglot
                from sqlglot import exp
            except ImportError:
                continue
            try:
                query = sqlglot.parse_one(data["current"], read="sqlite")
                if not isinstance(query, exp.Select) or len(list(query.find_all(exp.Table))) != 1:
                    continue
                if query.find(exp.Join) or query.find(exp.Subquery):
                    continue
                if metric == "filtered_rows" and query.find(exp.Where):
                    continue
            except (ValueError, RecursionError):
                continue
            except sqlglot.errors.SqlglotError:
                continue
            claim = "The captured single-table query lacks the operation reported by telemetry."
            need = "Verify the deployed query and the measurement source for this execution."
            report["conflicts"].append(dict(kind="query_shape", claim=claim, verify=need,
                                            evidence_ids=[row["id"], snapshot["id"]]))
            diagnosis.update(primary_root_cause=None, first_affected_component=None,
                             selected_hypothesis=None, causal_chain=[], confidence="low",
                             what_went_wrong=claim, evidence_ids=[row["id"], snapshot["id"]],
                             root_support="unresolved", domain="Unclassified")
            if "confidence_score" in diagnosis:
                diagnosis["confidence_score"] = 0
            diagnosis["missing_evidence"].append(need)
            for hypothesis in report["hypotheses"]:
                if row["id"] in hypothesis["evidence_ids"]:
                    hypothesis.update(status="open", reason=claim)
            report["evidence"].append(snapshot)
            return True
    return False


def schema_advice(report, options):
    diagnosis = report["diagnosis"]
    if diagnosis["domain"] != "Schema or data-contract change" or not diagnosis["primary_root_cause"]:
        return
    recovery = next((c for c in options if c["action_type"] == "advisory_recovery"), None)
    if not recovery:
        return
    records = {r["source"]: r for r in report["evidence"]}
    if not {"platform.json", "source.csv"} <= records.keys():
        return
    platform = records["platform.json"]["data"]
    source = records["source.csv"]["data"]
    required = set(platform.get("expected_schema", []))
    delivered = set(source["columns"])
    if not required - delivered:
        return
    if len(required - delivered) != 1:
        options.remove(recovery)
        return
    missing = next(iter(required - delivered))
    extra = delivered - required
    candidate = next(iter(extra)) if len(extra) == 1 else None
    node = next((n for n in platform["components"] if n["id"] == diagnosis["first_affected_component"]), {})
    path = node.get("file")
    manifest = records.get("source_manifest.json", {}).get("data", {})
    mapping = manifest.get("field_mapping", {})
    summary = source.get("mapped_summary", {})
    semantics = platform.get("field_semantics", {}).get(missing, {})
    confirmed = (candidate and mapping.get("required") == missing and mapping.get("delivered") == candidate
                 and mapping.get("unit") == semantics.get("unit")
                 and mapping.get("meaning") == semantics.get("meaning")
                 and mapping.get("owner") == next((n.get("owner") for n in platform["components"] if n.get("kind") == "source"), None)
                 and platform.get("currency")
                 and source["rows"] == manifest.get("expected_rows")
                 and summary.get("computed_revenue") is not None
                 and summary["computed_revenue"] == manifest.get("source_revenue")
                 and summary.get("contract_violations") == [])
    target = path or diagnosis["first_affected_component"]
    check = next(c for c in options if c["action_type"] == "investigate")
    check["description"] = (f"Ask the producer to confirm the meaning, units and type of {candidate or 'the replacement field'} "
                            f"against {missing} before changing the mapping in {target}.")
    check["target"]["path"] = path
    check["validation_steps"] = [check["description"]]
    if not confirmed or not path:
        options.remove(recovery)
        return
    recovery["target"]["path"] = path
    recovery["description"] = (f"Review a mapping from {candidate} to {missing} in {path} before schema validation. "
                               f"Confirm the producer contract with {mapping['owner']}.")
    recovery["rationale"] = (f"The producer declares {candidate} as {mapping['meaning'].replace('_', ' ')} in {mapping['unit']}. "
                             f"The mapped input passes the field checks and reconciles with the manifest.")
    recovery["evidence_ids"] = list(dict.fromkeys(recovery["evidence_ids"] +
        [records[name]["id"] for name in ("platform.json", "source.csv", "source_manifest.json")]))
    recovery["validation_steps"] = [f"Verify {source['rows']} rows and a completed-order total of {summary['computed_revenue']} "
                                   f"{platform['currency']} for this batch. Check the next publication against its own manifest."]
    recovery["rollback_plan"] = "Restore the previous mapping if the type, row count or revenue check fails. Hold publication until the source contract is reconciled."
    return recovery
