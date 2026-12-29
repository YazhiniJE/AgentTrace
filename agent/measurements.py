"""Typed measurements require a separate failed log from the same execution."""
from .evidence import instant

from .telemetry import SIGNALS


def anomalous(field, expected, actual):
    if any(type(x) not in (int, float) for x in (expected, actual)):
        return False
    if field in {"free_mb", "available_slots", "completed_predecessors", "scheduled_starts",
                 "worker_pool_size", "session_valid", "statement_valid", "write_granted"}:
        return actual < expected
    if field in {"http_status", "bigquery_status"}:
        return 200 <= expected < 300 and 400 <= actual < 600
    if field in {"query_rows", "filtered_rows", "joined_rows", "aggregate_total", "unit_total", "library_major"}:
        return actual != expected
    return actual > expected


def supported_measurements(store, upstream):
    run = store.first("run")
    failed = {s["component"] for s in run.get("steps", []) if s["status"] == "FAILED"}
    batch = run.get("batch_id")
    if not batch or run.get("status") != "FAILED":
        return
    for observation in store.retrieved.get("observations", []):
        data = observation["data"]
        component = data.get("component")
        if component not in upstream or component not in failed or data.get("batch_id") != batch:
            continue
        domain, fields = SIGNALS.get(data.get("source_kind"), (None, ""))
        comparison = data.get("comparison", {})
        field = comparison.get("attribute")
        if field not in fields.split() or not data.get("timestamp"):
            continue
        expected, actual = comparison["expected"], comparison["actual"]
        if not anomalous(field, expected, actual):
            continue
        for log in store.retrieved.get("logs", []):
            event = log["data"]
            if (event.get("component") != component or event.get("event") != "failed"
                    or event.get("batch_id") != batch or not event.get("timestamp")):
                continue
            delay = (instant(event["timestamp"]) - instant(data["timestamp"])).total_seconds()
            if run.get("started_at") and instant(data["timestamp"]) < instant(run["started_at"]):
                continue
            if run.get("ended_at") and instant(event["timestamp"]) > instant(run["ended_at"]):
                continue
            if 0 <= delay <= 900:
                yield domain, component, field, expected, actual, observation["id"], log["id"]
                break

# Independent service error codes, metric semantics and public interpretations.
# A coincident deviation without a corresponding rejection remains tentative.
REJECTIONS = {
    "completed_predecessors": ("PREREQUISITE_BLOCKED", "required earlier tasks were unfinished"),
    "type_conflicts": ("TYPE_CHECK_REJECTED", "field types failed the data contract"),
    "query_rows": ("QUERY_CARDINALITY_REJECTED", "the query returned the wrong number of rows"),
    "filtered_rows": ("FILTER_CARDINALITY_REJECTED", "the filter returned the wrong number of rows"),
    "joined_rows": ("JOIN_CARDINALITY_REJECTED", "the join produced the wrong number of rows"),
    "region_latency_ms": ("REGION_TIMEOUT", "the regional service exceeded its deadline"),
    "session_valid": ("SESSION_REJECTED", "the sign-in was invalid"),
    "oom_kills": ("OOM_TERMINATED", "the operating system stopped a process for lack of memory"),
    "http_status": ("HTTP_REQUEST_REJECTED", "the API returned an error"),
    "out_of_range_count": ("RANGE_CHECK_REJECTED", "values failed the permitted range check"),
    "library_major": ("INCOMPATIBLE_LIBRARY", "the library version was incompatible"),
}


def rejection(field, actual, expected, event):
    spec = REJECTIONS.get(field)
    if (not spec or event.get("error_type") != spec[0]
            or event.get("measured") != actual or event.get("limit_value") != expected
            or not anomalous(field, expected, actual)):
        return None
    if field == "session_valid" and (expected, actual) != (1, 0):
        return None
    if min(expected, actual) < 0:
        return None
    return spec[1]
