"""Plain-language descriptions of projected evidence, without inferring a cause."""
import re


def clean_label(value):
    return str(value).replace("_", " ")


def plain_claim(value):
    return re.sub(r"\bE-[a-z_]+-\d+\b", "the record", str(value), flags=re.I)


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
            "library_major": f"The software used version {actual} instead of version {expected}.",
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
