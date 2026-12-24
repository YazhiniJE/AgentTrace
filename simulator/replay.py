"""Offline replay of a fixed two-record publication workload."""
from contextlib import closing
from itertools import combinations
import sqlite3

FACTORS = {
    "release": ("runtime", "library_major", 1),
    "pool": ("config", "worker_pool_size", 4),
    "gateway": ("gateway", "http_status", 200),
}
BASE = {key: spec[2] for key, spec in FACTORS.items()}


def execute(settings):
    """Simulated gateway and connection pool, real in-memory SQLite publication."""
    if settings["gateway"] != 200:
        return 0, "HTTP request rejected"
    if settings["pool"] <= 0:
        return 0, "No connection available"
    if settings["release"] not in (1, 2):
        return 0, "Unsupported release"
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE output (id INTEGER PRIMARY KEY)")
        db.executemany("INSERT INTO output VALUES (?)", [(1,), (2,)])
        return db.execute("SELECT count(*) FROM output").fetchone()[0], "Published"


def snapshot(settings):
    count, _ = execute(settings)
    def event(second, **data):
        return dict(component="publisher", timestamp=f"2026-12-01T10:00:0{second}Z", **data)
    return dict(batch_id="trial", timestamp="2026-12-01T10:00:06Z",
                steps=[dict(component="publisher", status="FAILED" if count != 2 else "SUCCESS"),
                       dict(component="feed", upstream=["publisher"], status="SKIPPED" if count != 2 else "SUCCESS")],
                signal=dict(component="feed", metric="published_rows", rule="equals", expected=2, observed=count),
                observations=[event(i, source_kind=source, baseline={field: normal},
                                    reading={field: settings[name]})
                              for i,(name,(source, field, normal)) in enumerate(FACTORS.items(), 1)],
                logs=[event(5, event="failed" if count != 2 else "completed")])


def replay(package):
    """Only accept the evidence captured for this simulator's workload."""
    settings, ids = {}, []
    for row in package["evidence"]:
        data = row["data"]
        if row["source"] != "observations.json" or data.get("component") != "publisher":
            continue
        comp = data.get("comparison", {})
        for name, (source, field, normal) in FACTORS.items():
            if data.get("source_kind") == source and comp.get("attribute") == field:
                if name in settings or comp.get("expected") != normal:
                    raise ValueError("Ambiguous replay input")
                settings[name] = comp["actual"]
                ids.append(row["id"])
    if settings.keys() != BASE.keys():
        raise ValueError("Incomplete replay input")
    signal = package["incident"]["signals"][0]
    if execute(settings)[0] != signal["observed"] or execute(BASE)[0] != signal["expected"]:
        raise ValueError("Model cannot reproduce the observed and healthy controls")
    changed = [name for name in BASE if settings[name] != BASE[name]]
    trials, minimal = [], []
    for size in range(len(changed)+1):
        for reset in combinations(changed, size):
            trial = dict(settings)
            trial.update({name: BASE[name] for name in reset})
            count, outcome = execute(trial)
            restored = count == signal["expected"]
            if restored and not any(set(m).issubset(reset) for m in minimal):
                minimal.append(list(reset))
            trials.append(dict(reset=list(reset), rows=count, outcome=outcome, restored=restored))
    return dict(trials=trials, minimal_restoring_sets=minimal,
                evidence_ids=ids + package["incident"]["evidence_ids"],
                limitation="Only the isolated two-row model was tested. Live causation remains unverified.")
