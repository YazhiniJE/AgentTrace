"""Read-only follow-up checks and evidence comparison for a review revision."""
import json
from collections import defaultdict

from agent.evidence import FILES, contains_injection, instant, project, redact
from agent.measurements import rejection
from agent.telemetry import SIGNALS
from remediation.counterfactual import FILENAME, bounded_values, validate_tables


class ReviewInputError(ValueError):
    """Additional practice evidence did not pass the scoped input checks."""


def extend_practice(bundle, previous, supplied):
    """Append checked inputs to the temporary copy, preserving earlier submissions."""
    inputs = previous.get("review_inputs", {})
    if supplied is not None:
        if not isinstance(supplied, dict) or not supplied or set(supplied) - {"logs", "observations", "cases"}:
            raise ValueError("Use a JSON object with logs, observations or cases.")
        if contains_injection(supplied) or redact(supplied) != supplied:
            raise ValueError("Use sanitized records only.")
        inputs = dict(inputs)
        for kind, values in supplied.items():
            if not isinstance(values, list) or not values:
                raise ValueError("Provide a nonempty array of records.")
            inputs[kind] = inputs.get(kind, []) + values

    run = json.loads((bundle / FILES["run"]).read_text())
    nodes = {step["component"] for step in run["steps"]}
    end = instant(run["ended_at"])
    for kind in ("logs", "observations"):
        if kind not in inputs:
            continue
        path = bundle / FILES[kind]
        records = ([json.loads(line) for line in path.read_text().splitlines()]
                   if kind == "logs" else json.loads(path.read_text()))
        if len(inputs[kind]) > 8:
            raise ValueError("At most eight extra records per source.")
        for record in inputs[kind]:
            if not isinstance(record, dict) or record.get("batch_id") != run["batch_id"] or record.get("component") not in nodes:
                raise ValueError("Use the same batch and a component from the run.")
            if set(record) & {"run_id", "incident_id", "alert_id", "execution_id"}:
                raise ValueError("Only the batch ID is supported in practice cases.")
            timestamp = instant(record.get("timestamp"))
            if not 0 <= (end - timestamp).total_seconds() <= 900:
                raise ValueError("Record outside the incident window.")
            projected = project(kind, record)
            if projected != record or record in records:
                raise ValueError("Use only distinct normalized records.")
            if kind == "logs" and record.get("event") not in ("failed", "completed"):
                raise ValueError("Use a service failure or completion event.")
            if kind == "observations":
                fields = SIGNALS.get(record.get("source_kind"), ("", ""))[1].split()
                comparison = record.get("comparison", {})
                if comparison.get("attribute") not in fields or any(type(comparison.get(k)) not in (int, float) for k in ("expected", "actual")):
                    raise ValueError("Unsupported measurement.")
            records.append(projected)
        path.write_text("".join(json.dumps(r) + "\n" for r in records) if kind == "logs" else json.dumps(records))

    if "cases" in inputs:
        path = bundle / FILENAME
        if not path.is_file():
            raise ValueError("This case has no acceptance contract.")
        contracts = json.loads(path.read_text())
        if len(contracts) != 1 or contracts[0]["kind"] != "sql":
            raise ValueError("Expected a single SQL contract.")
        cases = contracts[0]["cases"]
        if len(cases) + len(inputs["cases"]) > 12:
            raise ValueError("At most 12 total test cases.")
        for test in inputs["cases"]:
            if not isinstance(test, dict) or set(test) != {"input", "expected"}:
                raise ValueError("Each case needs input and expected rows.")
            values = bounded_values(test["input"])
            validate_tables(values)
            expected = bounded_values(test["expected"])
            if not isinstance(expected, list) or not all(isinstance(row, list) for row in expected):
                raise ValueError("Expected an array of rows.")
            if any(existing["input"] == values for existing in cases):
                raise ValueError("Choose a distinct test input.")
            cases.append({"input": values, "expected": expected})
        path.write_text(json.dumps(contracts))
    return inputs


def evidence_checks(package):
    """Compare the recorded failure, measurements and output independently of the model."""
    records = defaultdict(list)
    for row in package["evidence"]:
        records[row["source"]].append(row)
    checks = []
    def add(text, *rows):
        checks.append({"text": text, "evidence_ids": [row["id"] for row in rows]})

    runs = records["run.json"]
    if runs:
        run = runs[0]
        for step in run["data"]["steps"]:
            node = step["component"]
            if step["status"] not in ("FAILED", "UNKNOWN"):
                continue
            logs = [row for row in records["logs.jsonl"] if row["data"].get("component") == node
                    and row["data"].get("event") == "failed"]
            readings = [row for row in records["observations.json"] if row["data"].get("component") == node
                        and row["data"].get("comparison")]
            if not logs:
                add(f"{node} has status {step['status']}. No failure log was available for this step.", run, *readings)
            for reading in readings:
                comp = reading["data"]["comparison"]
                field, actual, expected = comp["attribute"], comp["actual"], comp["expected"]
                matches = [log for log in logs if rejection(field, actual, expected, log["data"])
                           and reading["data"].get("timestamp") and log["data"].get("timestamp")
                           and 0 <= (instant(log["data"]["timestamp"]) - instant(reading["data"]["timestamp"])).total_seconds() <= 900]
                if matches:
                    code = matches[0]["data"]["error_type"]
                    add(f"{node} recorded {field} of {actual} against {expected} expected. "
                        f"The failure log confirms those values ({code}).", run, reading, matches[0])
                elif logs:
                    add(f"{node} recorded {field} of {actual} against {expected} expected. "
                        "The failure log does not independently confirm this reading.", run, reading, *logs)
        if run["data"]["status"] == "SUCCESS":
            add("The scheduler recorded a successful run. " + ", ".join(
                f"{s['component']} {s['status'].lower()}" for s in run["data"]["steps"]) + ".", run)

    if records["metrics.json"] and records["report.json"]:
        metrics, report = records["metrics.json"][0], records["report.json"][0]
        count = report["data"].get("row_count")
        measured = metrics["data"].get("report_rows")
        if count is not None and measured is not None:
            add(f"Saved report has {count} rows. Monitoring recorded {measured} rows. "
                f"Expected count was {metrics['data'].get('expected_rows', 'unknown')}.", report, metrics)
        if records["source.csv"] and records["source_manifest.json"]:
            source, manifest = records["source.csv"][0], records["source_manifest.json"][0]
            total = source["data"].get("computed_revenue")
            if total is not None:
                add(f"Source total {total}, manifest total {manifest['data'].get('source_revenue')} "
                    f"and published total {report['data'].get('revenue')}.", source, manifest, report)

    for conflict in package["investigation"]["conflicts"]:
        checks.append({"text": conflict["claim"], "evidence_ids": conflict["evidence_ids"]})
    proposal = package["recommendation"]
    trial = package["verification"].get("counterfactual")
    if trial:
        add(f"Original passed {trial['baseline_passed']}/{trial['total']} tests. "
            f"The proposed change passed {trial['candidate_passed']}/{trial['total']}.",
            *[row for row in package["evidence"] if row["id"] in (trial["contract_id"], proposal.get("snapshot_id"))])
    elif proposal["action_type"] == "proposed_patch":
        add("The captured revision and proposed diff passed static checks. No behavioral tests were supplied.",
            *[row for row in package["evidence"] if row["id"] in proposal["evidence_ids"]])
    return checks


def compare_revision(previous, package, feedback):
    old, new = previous["investigation"], package["investigation"]
    old_action, new_action = previous["recommendation"], package["recommendation"]
    old_sources = {r["source"]: r["sha256"] for r in previous["evidence"]}
    sources = {r["source"]: r["sha256"] for r in package["evidence"]}
    changed = sorted(name for name in sources if name in old_sources and sources[name] != old_sources[name])
    added = sorted(sources.keys() - old_sources.keys())
    removed = sorted(old_sources.keys() - sources.keys())
    same_action = all(old_action[k] == new_action[k] for k in ("action_type", "target", "proposed_diff"))
    if not new_action["proposed_diff"]:
        same_action = same_action and old_action["description"] == new_action["description"]
    old_cause, new_cause = old["diagnosis"]["primary_root_cause"], new["diagnosis"]["primary_root_cause"]
    same_cause = old_cause == new_cause and old["decision"] == new["decision"]
    summary = {
        "stage": "engineer_requested_investigation",
        "previous_revision": previous["approval"]["revision"],
        "comment": feedback,
        "same_cause": same_cause,
        "same_action": same_action,
        "previous_cause": old_cause,
        "previous_action": old_action["description"],
        "changed_sources": changed, "newly_read_sources": added, "no_longer_read": removed,
        "checks": evidence_checks(package),
        "missing_evidence": new["diagnosis"]["missing_evidence"],
    }
    if new["decision"] == "no_signal":
        summary["missing_evidence"] = []
    cause = "Diagnosis unchanged" if same_cause else "Diagnosis changed"
    action = "recommendation unchanged" if same_action else "recommendation changed"
    summary["summary"] = f"{cause}, {action}."
    sources = []
    if changed:
        sources.append("Updated records in " + ", ".join(changed) + ".")
    if added:
        sources.append("Newly read " + ", ".join(added) + ".")
    if removed:
        sources.append("No longer retrieved " + ", ".join(removed) + ".")
    if not changed and not added and not removed:
        summary["limitation"] = "The same evidence was available in both revisions."
        sources.append(summary["limitation"])
    if new["decision"] == "real_incident" and new_action["action_type"] == "investigate":
        summary["checks"].append({"text": new_action["description"], "evidence_ids": new_action["evidence_ids"]})
    if new_action["action_type"] == "advisory_recovery":
        summary["checks"].append({"text": new_action["rationale"], "evidence_ids": new_action["evidence_ids"]})
    prior_trial = previous["verification"].get("counterfactual")
    current_trial = package["verification"].get("counterfactual")
    if prior_trial and current_trial and prior_trial["total"] != current_trial["total"]:
        sources.append(f"The validation set grew from {prior_trial['total']} to {current_trial['total']} cases."
                       if prior_trial["total"] < current_trial["total"] else
                       f"The validation set shrank from {prior_trial['total']} to {current_trial['total']} cases.")
    summary["sources"] = " ".join(sources)
    package["followup"] = summary
    package["trace"].append(summary)
