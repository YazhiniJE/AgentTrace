"""Offline workload probes. Only operational records cross into the investigator."""
import json
import sqlite3
import traceback
from datetime import datetime, timedelta, timezone
from contextlib import closing
from dataclasses import dataclass

from agent.evidence import bounded_read

DOMAINS = {
    "ecommerce": ("orders", "fulfillment", "dispatch_board"),
    "banking": ("ledger", "reconciler", "settlement"),
    "healthcare": ("lab_feed", "validator", "clinical_summary"),
    "saas": ("webhook", "processor", "usage_dashboard"),
    "cloud": ("pubsub", "bigquery_worker", "analytics_view"),
}


@dataclass(frozen=True)
class Probe:
    source: str
    attribute: str
    baseline: int
    injected: int
    error: str


# No playbook IDs or expected diagnoses in the telemetry.
PROBES = {
    "job_timeout": Probe("scheduler", "elapsed_seconds", 60, 301, "DeadlineExceeded"),
    "upstream_failure": Probe("scheduler", "completed_predecessors", 2, 1, "DependencyBlocked"),
    "missed_schedule": Probe("scheduler", "scheduled_starts", 1, 0, "StartDeadlineExceeded"),
    "column_renamed": Probe("catalog", "renamed_fields", 0, 1, "UnknownField"),
    "type_changed": Probe("catalog", "type_conflicts", 0, 1, "IncompatibleType"),
    "field_removed": Probe("catalog", "missing_fields", 0, 1, "RequiredFieldAbsent"),
    "sql_syntax_error": Probe("query_engine", "statement_valid", 1, 0, "OperationalError"),
    "incorrect_join": Probe("query_engine", "joined_rows", 2, 4, "CardinalityMismatch"),
    "invalid_aggregation": Probe("query_engine", "aggregate_total", 30, 15, "BalanceMismatch"),
    "bigquery_outage": Probe("provider", "bigquery_status", 200, 503, "ServiceUnavailable"),
    "quota_exceeded": Probe("provider", "available_slots", 10, 0, "ResourceExhausted"),
    "regional_degradation": Probe("provider", "region_latency_ms", 120, 8500, "DeadlineExceeded"),
    "permission_denied": Probe("iam", "write_granted", 1, 0, "Forbidden"),
    "expired_token": Probe("iam", "session_valid", 1, 0, "Unauthenticated"),
    "connection_timeout": Probe("network", "tcp_handshake_ms", 20, 5000, "TimeoutError"),
    "disk_full": Probe("host", "free_mb", 4096, 0, "ENOSPC"),
    "memory_exhaustion": Probe("host", "oom_kills", 0, 1, "OutOfMemory"),
    "incorrect_config": Probe("config", "worker_pool_size", 8, 0, "PoolUnavailable"),
    "api_rate_limit": Probe("gateway", "http_status", 200, 429, "TooManyRequests"),
    "api_error": Probe("gateway", "http_status", 200, 500, "InternalServerError"),
    "api_timeout": Probe("gateway", "response_ms", 100, 30000, "TimeoutError"),
    "duplicate_records": Probe("profiler", "duplicate_keys", 0, 1, "UniqueViolation"),
    "null_values": Probe("profiler", "null_count", 0, 1, "NullViolation"),
    "distribution_shift": Probe("profiler", "out_of_range_count", 0, 2, "RangeViolation"),
    "python_exception": Probe("runtime", "uncaught_exceptions", 0, 1, "ZeroDivisionError"),
    "dependency_mismatch": Probe("runtime", "library_major", 2, 3, "ImportError"),
    "logic_error": Probe("runtime", "unit_total", 30, 3, "InvariantViolation"),
}


def measure(probe, frames):
    """Execute isolated SQL, contract, profiling and Python probes locally."""
    if probe.source == "query_engine":
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript("CREATE TABLE t(id INTEGER, v INTEGER); INSERT INTO t VALUES(1,10),(2,20);")
            if probe.attribute == "statement_valid":
                try:
                    db.execute("SELECT FROM t")
                except sqlite3.OperationalError as exc:
                    frames.extend({"line": f.lineno} for f in traceback.extract_tb(exc.__traceback__))
                    return 0
                return 1
            query = ("SELECT count(*) FROM t a JOIN t b ON a.id=a.id"
                     if probe.attribute == "joined_rows" else "SELECT avg(v) FROM t")
            return db.execute(query).fetchone()[0]
    if probe.source == "catalog":
        expected = {"id": int, "value": int}
        schema = dict(expected)
        if probe.attribute == "renamed_fields":
            schema["amount"] = schema.pop("value")
        elif probe.attribute == "missing_fields":
            del schema["value"]
        else:
            schema["value"] = str
        return sum(schema.get(k) != v for k, v in expected.items())
    if probe.source == "profiler":
        if probe.attribute == "duplicate_keys":
            keys = [1, 1, 2]
            return len(keys) - len(set(keys))
        if probe.attribute == "null_count":
            return [10, None, 20].count(None)
        return sum(v > 100 for v in [10, 120, 180])
    if probe.attribute == "uncaught_exceptions":
        try:
            sum([]) / len([])
        except ZeroDivisionError as exc:
            frames.extend({"line": f.lineno} for f in traceback.extract_tb(exc.__traceback__))
            return 1
        return 0
    if probe.attribute == "unit_total":
        return sum([10, 20]) // 10
    return probe.injected


def simulate(session, number, domain, scenario, write_json):
    batch = f"{session.name}-{number:04d}"
    path = session / batch
    path.mkdir()
    source, worker, target = DOMAINS[domain]
    nodes = (source, worker, target)
    start = datetime.now(timezone.utc) - timedelta(microseconds=4)

    def stamp(offset):
        return (start + timedelta(microseconds=offset)).isoformat()

    def record(component, offset, **fields):
        return dict(component=component, batch_id=batch, timestamp=stamp(offset), **fields)

    probe = PROBES.get(scenario)
    if not probe and scenario != "normal":
        raise ValueError("Unknown workload probe")
    origin = source if probe and probe.source in ("provider", "gateway", "scheduler") else worker
    observations, changes, code, alerts = [], [], [], []
    history = []
    if number > 1:
        previous = session / f"{session.name}-{number-1:04d}"
        if previous.is_dir() and not previous.is_symlink():
            prior = json.loads(bounded_read(previous, "run.json"))
            history = [dict(component=s["component"], status=s["status"],
                            timestamp=prior["ended_at"], execution_id=prior["batch_id"])
                       for s in prior["steps"]]
    logs = [record(origin, 0, event="scheduled", level="INFO")]
    failed = False
    if probe:
        frames = []
        actual = measure(probe, frames)
        failed = actual != probe.baseline
        observations.append(record(origin, 1, source_kind=probe.source,
                                   baseline={probe.attribute: probe.baseline},
                                   reading={probe.attribute: actual}))
        if probe.source in ("runtime", "config", "iam", "catalog"):
            changes.append(record(origin, 0, event=probe.source + "_updated",
                                  previous_version=1, current_version=2))
        if probe.source == "runtime":
            code.append(record(origin, 0, event="release_2", status="deployed"))
    if failed:
        logs.append(record(origin, 2, event="failed", level="ERROR", error_type=probe.error))
        if frames:
            logs[-1]["frames"] = frames
        alerts.append(record(target, 4, alert_id=batch + "-a", metric="freshness", message=f"{target} did not refresh", expected=1, observed=0))
    else:
        logs.append(record(origin, 2, event="completed", level="INFO"))
    steps = []
    for node in nodes:
        state = "SUCCESS"
        if failed and nodes.index(node) >= nodes.index(origin):
            state = "FAILED" if node == origin else "SKIPPED"
        steps.append(dict(component=node, status=state))
    status = "FAILED" if failed else "SUCCESS"
    metrics = dict(batch_id=batch, fresh=not failed, expected_rows=2, input_rows=2, report_rows=0 if failed else 2)
    report = dict(batch_id=batch, row_count=metrics["report_rows"], updated_at=stamp(3))
    if failed:
        report = dict(row_count=0)
    platform = dict(components=[dict(id=n, kind=k) for n, k in zip(nodes, ("source","worker","view"))],
                    dependencies=[dict(upstream=a, downstream=b) for a,b in zip(nodes,nodes[1:])],
                    sla={"report_must_match_latest_batch": True})
    run = dict(batch_id=batch, started_at=stamp(0), ended_at=stamp(3), status=status, steps=steps)
    (path/"logs.jsonl").write_text("".join(json.dumps(x)+"\n" for x in logs), encoding="utf-8")
    for name, data in (("platform",platform), ("report",report), ("run",run), ("metrics",metrics),
                       ("past_incidents",history), ("observations",observations), ("changes",changes), ("code_snapshot",code),
                       ("alerts",alerts)):
        write_json(path/(name+".json"), data)
    write_json(session.parent/"latest.json", {"session":session.name, "run":batch})
    return dict(run=str(path), status=status, metrics=metrics, alerts=alerts)
