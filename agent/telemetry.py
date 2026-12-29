"""Normalize snapshots from read-only monitoring exports before projection."""
# A connector supplies measurements, never the target playbook.
SIGNALS = {
    "scheduler": ("pipeline", "elapsed_seconds completed_predecessors scheduled_starts"),
    "catalog": ("schema", "renamed_fields type_conflicts missing_fields"),
    "query_engine": ("sql", "statement_valid query_rows filtered_rows joined_rows aggregate_total"),
    "provider": ("cloud", "bigquery_status available_slots region_latency_ms"),
    "iam": ("access", "write_granted session_valid"),
    "network": ("access", "tcp_handshake_ms"),
    "host": ("infra", "free_mb oom_kills"),
    "config": ("infra", "worker_pool_size"),
    "gateway": ("dependency", "http_status response_ms"),
    "profiler": ("quality", "duplicate_keys null_count out_of_range_count"),
    "runtime": ("code", "uncaught_exceptions library_major unit_total"),
}


def normalize(record):
    """Map a paired snapshot to one comparison without copying arbitrary fields."""
    if "reading" not in record and "baseline" not in record:
        return record
    source = record.get("source_kind")
    _, allowed = SIGNALS.get(source, (None, ""))
    baseline, reading = record.get("baseline"), record.get("reading")
    if not isinstance(baseline, dict) or not isinstance(reading, dict):
        raise ValueError("Expected two snapshots")
    fields = set(allowed.split()).intersection(baseline, reading)
    if len(fields) != 1 or "comparison" in record:
        raise ValueError("Expected one unambiguous metric per event")
    field = fields.pop()
    result = {k: record[k] for k in ("component", "timestamp", "batch_id", "alert_id",
              "incident_id", "execution_id", "run_id", "source_kind") if k in record}
    result["comparison"] = {"attribute": field, "expected": baseline[field], "actual": reading[field]}
    return result
