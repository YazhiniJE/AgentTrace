"""Plain-language descriptions of projected evidence, without inferring a cause."""
import re


def clean_label(value):
    return str(value).replace("_", " ")


def plain_claim(value):
    return re.sub(r"\bE-[a-z_]+-\d+\b", "the record", str(value), flags=re.I)


SOURCE_NAMES = {
    "alerts.json": "Alert", "run.json": "Run", "logs.jsonl": "Log",
    "observations.json": "Reading", "metrics.json": "Metrics", "report.json": "Report",
    "platform.json": "Configuration", "source.csv": "Source", "source_manifest.json": "Manifest",
    "changes.json": "Change", "code_snapshot.json": "Code", "past_incidents.json": "History",
    "remediation_targets.json": "Target", "remediation_validation.json": "Tests",
}


def source_name(source):
    return SOURCE_NAMES.get(source, "Record")


def event_name(event):
    if event in SOURCE_NAMES:
        return SOURCE_NAMES[event] + " recorded"
    return clean_label(event).capitalize()


def usage_label(mode):
    return {
        "langgraph_llm": "AI investigation",
        "llm_remediation": "AI recommendation",
        "llm_generation_and_verification": "AI proposals and independent checks",
        "deterministic_verification_ranking": "Selection based on test results",
        "deterministic_remediation": "Rule-based recommendation",
        "remediation_model_unavailable": "Recommendation model unavailable",
    }.get(mode, clean_label(mode).capitalize())


def cited_reading(investigation):
    """Only a unique comparison cited for the diagnosed component can supply values."""
    diagnosis = investigation["diagnosis"]
    component = diagnosis.get("first_affected_component")
    if not component or investigation.get("conflicts"):
        return None
    readings = [row["data"].get("comparison") for row in investigation["evidence"]
                if row["id"] in diagnosis["evidence_ids"] and row["source"] == "observations.json"
                and row["data"].get("component") == component]
    if len(readings) != 1 or not readings[0]:
        return None
    reading = readings[0]
    if any(reading.get(key) is None for key in ("attribute", "actual", "expected")):
        return None
    return reading


MEASURES = {
    "completed_predecessors": "completed prerequisites",
    "type_conflicts": "field type conflicts",
    "query_rows": "query result rows",
    "filtered_rows": "rows after filtering",
    "joined_rows": "rows after the join",
    "region_latency_ms": "response time in milliseconds",
    "http_status": "HTTP status",
    "out_of_range_count": "values outside the allowed range",
    "oom_kills": "tasks stopped for lack of memory",
    "library_major": "library version",
    "session_valid": "session validity",
    "worker_pool_size": "worker count",
    "available_slots": "available slots",
    "elapsed_seconds": "duration in seconds",
    "response_ms": "response time in milliseconds",
    "free_mb": "free space in MB",
    "tcp_handshake_ms": "connection time in milliseconds",
}


def measured_cause(investigation):
    reading = cited_reading(investigation)
    if not reading:
        return None
    node = clean_label(investigation["diagnosis"]["first_affected_component"]).capitalize()
    field, actual, expected = reading["attribute"], reading["actual"], reading["expected"]
    if field == "library_major":
        return f"{node} library is version {actual}, expected {expected}."
    if field == "session_valid" and (actual, expected) == (0, 1):
        return f"{node} sign-in was invalid. A valid session was required."
    if field == "http_status":
        return f"The connected service for {node} returned HTTP {actual}, expected {expected}."
    if field == "oom_kills":
        return f"A task ran out of memory in {node}. The system stopped {actual} tasks, expected {expected}."
    if field == "region_latency_ms":
        return f"{node} took {actual} ms to respond, expected {expected} ms."
    if field in ("query_rows", "filtered_rows", "joined_rows"):
        rows = "row" if actual == 1 else "rows"
        suffix = {"query_rows": "", "filtered_rows": " after filtering", "joined_rows": " after the join"}[field]
        return f"{node} returned {actual} {rows}{suffix}, expected {expected}."
    label = MEASURES.get(field, clean_label(field))
    return f"{node} recorded {actual} {label}, expected {expected}."


def recommended_fix(package):
    """Describe the selected action without changing the verified proposal."""
    proposal = package["recommendation"]
    fallback = proposal["description"]
    reading = cited_reading(package["investigation"])
    if not reading or proposal["action_type"] == "monitor":
        return fallback
    component = proposal["target"].get("component")
    if not component or component != package["investigation"]["diagnosis"]["first_affected_component"]:
        return fallback
    node = clean_label(component).capitalize()
    field, actual, expected = reading["attribute"], reading["actual"], reading["expected"]
    if proposal["action_type"] == "investigate":
        if field == "http_status":
            return f"Escalate {node}’s HTTP {actual} response. Check for HTTP {expected} after the owner confirms availability."
        if field == "region_latency_ms":
            return f"Escalate {node}’s {actual} ms response time to the provider. Recheck the {expected} ms target after the owner confirms service health."
        if field == "out_of_range_count":
            return f"Trace the {actual} out-of-range values in {node}. Recheck the count against {expected} after the owner confirms the allowed range."
        return fallback
    if proposal["action_type"] not in ("advisory_recovery", "proposed_patch"):
        return fallback
    if field == "library_major":
        return f"Restore {node}’s library from version {actual} to {expected} after the owner confirms compatibility."
    if field == "completed_predecessors":
        return f"Check the unfinished prerequisites for {node}. Retry after the owner confirms the count rose from {actual} to {expected}."
    if field == "session_valid" and (actual, expected) == (0, 1):
        return f"Restore {node}’s session after the owner confirms the required access."
    if field == "oom_kills":
        return f"Review memory capacity for {node} after the owner confirms the workload limits. Check that memory stops fall from {actual} to {expected}."
    if field == "type_conflicts":
        return f"Correct {node}’s {actual} type conflicts after the owner confirms the schema. Check that the count returns to {expected}."
    if field in ("query_rows", "joined_rows", "filtered_rows"):
        operation = {"query_rows": "query", "joined_rows": "join", "filtered_rows": "filter"}[field]
        return f"Review {node}’s {operation} after the owner confirms the expected output. Check that the row count changes from {actual} to {expected}."
    if field in MEASURES:
        return f"Review {node}’s {MEASURES[field]} after the owner confirms the target. Check for a change from {actual} to {expected}."
    return fallback


def verification_label(verification, *, schema_checked=False):
    if verification["status"] == "supported_advice":
        if verification.get("behavioral_validation") == "passed":
            return "Backed by evidence and tested in isolation"
        if schema_checked:
            return "Backed by evidence; captured schema mapping tested"
        return "Backed by evidence, not yet tested"
    return clean_label(verification["status"]).capitalize()


def remaining_gaps(package):
    gaps = list(package["investigation"]["diagnosis"].get("missing_evidence", []))
    proposal = package["recommendation"]
    if proposal["action_type"] != "monitor":
        if not proposal["target"].get("path"):
            gaps.append("The affected file or setting is unknown.")
        if not proposal["target"].get("revision"):
            gaps.append("The deployed revision is unknown.")
        if package["verification"].get("behavioral_validation") == "not_run":
            gaps.append("The proposed pipeline change has not been behaviorally tested."
                        if schema_checked(package) else "No behavioral validation has been run.")
    return list(dict.fromkeys(gaps))


def schema_checked(package):
    """CRT validates the data mapping, while executable patch tests remain separate."""
    return (package["recommendation"]["action_type"] == "advisory_recovery"
            and any(trial["fix"] == "rename_field" and trial["status"] == "passed"
                    for trial in package.get("crt", {}).get("trials", [])))


def describe(record):
    data = record["data"]
    source = record["source"]
    node = clean_label(data.get("component", "the service")).capitalize()
    if source == "observations.json" and data.get("comparison"):
        comparison = data["comparison"]
        field = comparison["attribute"]
        actual, expected = comparison["actual"], comparison["expected"]
        if field == "session_valid" and actual in (0, 1):
            return f"{node} recorded a valid sign-in." if actual else f"{node} reported that the sign-in was no longer valid."
        if field == "http_status" and isinstance(actual, int):
            if actual == 503:
                return f"{node} reported that the service was unavailable."
            if 200 <= actual < 300:
                return f"{node} reported a successful response."
        phrases = {
            "completed_predecessors": f"{actual} of {expected} earlier tasks finished.",
            "type_conflicts": f"{actual} fields had a different format than expected.",
            "query_rows": f"The query returned {actual} rows instead of {expected}.",
            "filtered_rows": f"The filter returned {actual} rows instead of {expected}.",
            "joined_rows": f"Combining the data produced {actual} records instead of {expected}.",
            "region_latency_ms": f"The service took {actual} milliseconds to respond instead of {expected}.",
            "oom_kills": f"The system stopped {actual} tasks because it ran out of memory.",
            "out_of_range_count": f"{actual} values fell outside the expected range.",
            "library_major": f"The installed library version was {actual}. The required version was {expected}.",
        }
        return phrases.get(field, f"{node} recorded {clean_label(field)} of {actual}. The expected value was {expected}.")
    if source == "run.json":
        parts = []
        for step in data.get("steps", [])[:5]:
            state = {"FAILED": "failed", "SKIPPED": "was skipped", "SUCCESS": "finished",
                     "UNKNOWN": "had no recorded outcome"}.get(step["status"], "had an unknown outcome")
            parts.append(f"{clean_label(step['component']).capitalize()} {state}.")
        return " ".join(parts) or f"The run was marked {clean_label(data['status']).lower()}."
    if source == "logs.jsonl":
        if data.get("event") in ("failed", "completed"):
            text = f"The log shows that {node.lower()} {data['event']}."
            if "error_type" in data and "measured" in data and "limit_value" in data:
                text += f" {clean_label(data['error_type']).capitalize()} ({data['measured']} versus {data['limit_value']})."
            return text
        if data.get("event") == "delivery_status" and "file_present" in data:
            return "The file arrived." if data["file_present"] else "The expected file was missing."
        return f"{node} recorded the event “{clean_label(data.get('event', 'unknown'))}”."
    if source == "platform.json" and data.get("dependencies"):
        return " ".join(f"{clean_label(e['downstream']).capitalize()} depends on {clean_label(e['upstream'])}."
                        for e in data["dependencies"][:4] if "downstream" in e and "upstream" in e)
    if source == "metrics.json" and "report_rows" in data:
        text = f"The report contained {data['report_rows']} records."
        if "fresh" in data:
            text += " It was up to date." if data["fresh"] else " It had not been updated."
        if "report_revenue" in data:
            text += f" Sales totaled {data['report_revenue']}."
        return text
    if source == "source_manifest.json" and "expected_rows" in data:
        text = f"The source listed {data['expected_rows']} expected records."
        if "source_revenue" in data:
            text += f" Original sales totaled {data['source_revenue']}."
        return text
    if source == "report.json" and "row_count" in data:
        return f"The saved report contained {data['row_count']} records."
    if source == "source.csv":
        return f"The original file contained {data['rows']} records."
    if source == "alerts.json":
        if data.get("metric") == "tiles_published":
            return f"The map showed {data.get('observed')} of {data.get('expected')} expected sections."
        if data.get("metric") == "revenue_drop":
            return f"Sales were {data.get('observed')}, below the alert threshold of {data.get('expected')}."
        return f"{node} raised an alert about {clean_label(data.get('metric', 'an unexpected result'))}."
    if data.get("event"):
        return f"{node} recorded {clean_label(data['event'])}."
    return "See the original record for details."


def facts(records):
    return {record["id"]: describe(record) for record in records}
