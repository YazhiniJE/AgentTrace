"""Read bounded execution snapshots from any telemetry exporter."""
import json
import math
import operator
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .evidence import FILES, MAX_BYTES, MAX_RECORDS, identifier, instant, invalid_constant, project

BREACH = {"max": operator.gt, "min": operator.lt, "equals": operator.ne}


def convert(snapshot):
    """Validate one execution. No platform registry or inferred failure logs."""
    batch = identifier(snapshot["batch_id"])
    end = instant(snapshot["timestamp"])
    steps = snapshot["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_RECORDS:
        raise ValueError("Invalid steps")
    nodes = {identifier(s["component"]) for s in steps}
    if len(nodes) != len(steps):
        raise ValueError("Duplicate component")
    edges = []
    for step in steps:
        if step["status"] not in ("SUCCESS", "FAILED", "SKIPPED", "UNKNOWN"):
            raise ValueError("Invalid status")
        parents = step.get("upstream", [])
        if not isinstance(parents, list):
            raise ValueError("Invalid upstream")
        for parent in parents:
            if parent not in nodes or parent == step["component"]:
                raise ValueError("Invalid dependency")
            edges.append({"upstream": parent, "downstream": step["component"]})
    statuses = {s["status"] for s in steps}
    status = "FAILED" if "FAILED" in statuses else "SUCCESS" if statuses == {"SUCCESS"} else "UNKNOWN"
    signal = snapshot["signal"]
    component = identifier(signal["component"])
    metric = identifier(signal["metric"])
    if component not in nodes:
        raise ValueError("Unknown target")
    actual, limit = signal["observed"], signal["expected"]
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (actual, limit)):
        raise ValueError("Invalid measurement")
    breached = BREACH[signal["rule"]](actual, limit)
    alert = dict(alert_id="signal", batch_id=batch, timestamp=end.isoformat(),
                 component=component, metric=metric, observed=actual, expected=limit)
    data = {
        "config": project("config", {"components": [{"id": n} for n in sorted(nodes)],
                                     "dependencies": edges}),
        "run": project("run", dict(batch_id=batch, ended_at=end.isoformat(), status=status, steps=steps)),
        "alerts": [project("alerts", alert)] if breached else [],
    }
    for kind in ("metrics", "manifest"):
        if kind in snapshot:
            record = snapshot[kind]
            if record.get("batch_id", batch) != batch:
                raise ValueError("Unrelated aggregate")
            data[kind] = project(kind, dict(record, batch_id=batch))
    data["config"]["sla"] = project("sla", snapshot.get("sla", {}))
    for kind in ("logs", "observations", "changes", "code"):
        records = snapshot.get(kind, [])
        if not isinstance(records, list) or len(records) > MAX_RECORDS:
            raise ValueError("Invalid records")
        data[kind] = []
        for record in records:
            if record["component"] not in nodes or record.get("batch_id", batch) != batch:
                raise ValueError("Unrelated record")
            if instant(record["timestamp"]) > end:
                raise ValueError("Future record")
            row = project(kind, dict(record, batch_id=batch))
            if kind == "observations":
                row.pop("domain", None)
            data[kind].append(row)
    return data


def consume(stream, process):
    rejected = 0
    while raw := stream.readline(MAX_BYTES + 1):
        try:
            if len(raw) > MAX_BYTES:
                while raw and not raw.endswith(b"\n"):
                    raw = stream.readline(MAX_BYTES + 1)
                raise ValueError("Oversized snapshot")
            data = convert(json.loads(raw, parse_constant=invalid_constant))
            payload = {FILES[k]: ("".join(json.dumps(r)+"\n" for r in v)
                                  if k == "logs" else json.dumps(v)).encode() for k,v in data.items()}
            if any(len(v) > MAX_BYTES for v in payload.values()):
                raise ValueError("Oversized output")
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            rejected += 1
            print("Rejected invalid telemetry snapshot", file=sys.stderr, flush=True)
            continue
        print("Batch", data["run"]["batch_id"], flush=True)
        if not data["alerts"]:
            print("Signal within limit", flush=True)
            continue
        with TemporaryDirectory() as tmp:
            for name, content in payload.items():
                (Path(tmp)/name).write_bytes(content)
            process(Path(tmp).resolve())
    return rejected
