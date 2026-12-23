"""Run the local data platform and generate evidence for a future RCA agent."""
import argparse
import json
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from monitoring.signals import observe
from pipelines.ingestion import ingest
from pipelines.transformation import transform
from pipelines.warehouse import load, read_report
from simulator.incidents import DOMAINS, PROBES, simulate
from simulator.scenarios import SCENARIOS, deliver

ROOT = Path(__file__).resolve().parent
SEED = ROOT / "data" / "orders.csv"
PLATFORM = ROOT / "monitoring" / "platform.json"


def now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, value):
    # Atomic replacement prevents the dashboard reading a partial JSON file.
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def start_session(runtime):
    runtime = Path(runtime).resolve()
    runtime.mkdir(parents=True, exist_ok=True)
    session = runtime / uuid.uuid4().hex[:12]
    session.mkdir()
    return session


def run_batch(session, number, scenario, domain=None):
    """Execute a real pipeline run; record observations, never a diagnosis."""
    if domain or scenario in PROBES:
        return simulate(session, number, domain or "ecommerce", scenario, write_json)
    batch_id = f"{session.name}-{number:04d}"
    run = session / batch_id
    run.mkdir()
    config = json.loads(PLATFORM.read_text(encoding="utf-8"))
    write_json(run / "platform.json", config)
    db_path = session / "warehouse.sqlite3"
    previous = read_report(db_path)
    started = now()
    clock = time.perf_counter()
    records = []
    changes = []
    steps = []

    def log(component, level, event, **detail):
        record = {
            "evidence_id": f"{batch_id}:log:{len(records)+1}",
            "timestamp": now(), "batch_id": batch_id, "component": component,
            "level": level, "event": event, **detail,
        }
        records.append(record)
        # Append as work happens, including failures.
        with (run / "logs.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

    source_path = run / "source.csv"
    manifest = deliver(SEED, source_path, scenario)
    manifest.update({"batch_id": batch_id, "timestamp": now(),
                     "evidence_id": f"{batch_id}:manifest"})
    write_json(run / "source_manifest.json", manifest)
    log("orders_source", "INFO", "batch_expected",
        expected_rows=manifest["expected_rows"], schema_version=manifest["schema_version"])
    log("orders_source", "INFO", "delivery_status", file_present=source_path.exists())

    if number > 1:
        previous_manifest = json.loads(
            (session / f"{session.name}-{number-1:04d}" / "source_manifest.json")
            .read_text(encoding="utf-8"))
        previous_version = previous_manifest["schema_version"]
        if previous_version != manifest["schema_version"]:
            changes.append({
                "evidence_id": f"{batch_id}:change:1", "timestamp": now(),
                "component": "orders_source", "event": "source_contract_version_changed",
                "previous_version": previous_version,
                "current_version": manifest["schema_version"]
            })
    write_json(run / "changes.json", changes)

    actual_columns = None
    input_rows = None
    current = "ingestion"
    try:
        log(current, "INFO", "started")
        actual_columns, rows = ingest(source_path)
        input_rows = len(rows)
        log(current, "INFO", "completed", rows=input_rows, actual_columns=actual_columns)
        steps.append({"component": current, "status": "SUCCESS"})
        current = "transformation"
        log(current, "INFO", "started", expected_columns=config["expected_schema"])
        transformed = transform(actual_columns, rows, config["expected_schema"])
        log(current, "INFO", "completed", rows=len(transformed))
        steps.append({"component": current, "status": "SUCCESS"})
        current = "warehouse"
        log(current, "INFO", "started")
        load(db_path, batch_id, transformed, now())
        log(current, "INFO", "completed", rows=len(transformed))
        steps.append({"component": current, "status": "SUCCESS"})
        status = "SUCCESS"
    except (OSError, ValueError, TypeError, KeyError) as exc:
        log(current, "ERROR", "failed", error_type=type(exc).__name__, message=str(exc))
        steps.append({"component": current, "status": "FAILED"})
        status = "FAILED"
    # SQL failures are operational evidence, not a reason to fabricate a diagnosis.
    except sqlite3.Error as exc:
        log(current, "ERROR", "failed", error_type=type(exc).__name__, message=str(exc))
        steps.append({"component": current, "status": "FAILED"})
        status = "FAILED"

    for stage in ("ingestion", "transformation", "warehouse"):
        if stage not in {s["component"] for s in steps}:
            steps.append({"component": stage, "status": "SKIPPED"})
            log(stage, "INFO", "skipped", reason="upstream stage did not complete")

    report = read_report(db_path)
    alerts = observe(batch_id, report, manifest, previous, config["sla"])
    for alert in alerts:
        alert["batch_id"] = batch_id
        alert["timestamp"] = now()
        log("sales_report", "WARNING", "alert_fired", alert_id=alert["alert_id"])

    metadata = {"batch_id": batch_id, "started_at": started, "ended_at": now(),
                "status": status, "steps": steps, "evidence_id": f"{batch_id}:run"}
    metrics = {"batch_id": batch_id, "evidence_id": f"{batch_id}:metrics",
               "duration_seconds": round(time.perf_counter() - clock, 6),
               "input_rows": input_rows, "actual_columns": actual_columns,
               "expected_rows": manifest["expected_rows"],
               "report_rows": report["row_count"], "report_revenue": report["revenue"],
               "previous_revenue": previous["revenue"],
               "report_batch_id": report["batch_id"],
               "fresh": report["batch_id"] == batch_id}
    write_json(run / "run.json", metadata)
    write_json(run / "metrics.json", metrics)
    write_json(run / "report.json", report)
    write_json(run / "alerts.json", alerts)
    write_json(session.parent / "latest.json",
               {"session": session.name, "run": batch_id})
    return {"run": str(run), "status": status, "metrics": metrics, "alerts": alerts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("demo", "live", "list-scenarios"))
    parser.add_argument("--scenario", choices=(*SCENARIOS, *PROBES), default="schema")
    parser.add_argument("--interval", type=float, default=5)
    parser.add_argument("--cycles", type=int, default=6)
    parser.add_argument("--domain", choices=DOMAINS)
    args = parser.parse_args()
    if args.scenario in PROBES:
        args.domain = args.domain or "ecommerce"
    elif args.domain and args.scenario != "normal":
        parser.error("Legacy CSV scenarios use the original pipeline. Omit --domain.")
    if args.mode == "list-scenarios":
        print("Original CSV:", *SCENARIOS)
        print("Workloads:", *DOMAINS)
        print("Probes:", *PROBES)
        return
    if args.interval <= 0 or args.cycles < 2:
        parser.error("--interval must be positive and --cycles at least 2")
    session = start_session(ROOT / "runtime")
    print(f"Session: {session}", flush=True)
    count = 2 if args.mode == "demo" else args.cycles
    for n in range(1, count + 1):
        # A healthy baseline, then one abnormal batch, then recovery in live mode.
        scenario = args.scenario if n % 3 == 2 else "normal"
        result = run_batch(session, n, scenario, args.domain)
        print(f"Batch {n}: {result['status']} | alerts: {len(result['alerts'])}", flush=True)
        for alert in result["alerts"]:
            print(f"  {alert['metric']}: {alert['message']}", flush=True)
        print(f"  Evidence: {result['run']}", flush=True)
        if args.mode == "live" and n < count:
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
