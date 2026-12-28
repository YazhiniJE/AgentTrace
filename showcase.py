"""Independent Level 01 practice incidents and reproducible offline demo."""
import argparse
import json
import platform
from html import escape
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

from agent.evidence import FILES
from agent.report import save
from agent.stream import convert
from agent.workflow import investigate
from main import start_session, write_json

ROOT = Path(__file__).resolve().parent
# Synthetic telemetry from an observatory. No simulator imports or label files in bundles.
PROBES = {
    "schedule": ("shutter", "scheduler", "completed_predecessors", 4, 3),
    "catalog": ("star_index", "catalog", "type_conflicts", 0, 2),
    "join": ("crossmatch", "query_engine", "joined_rows", 317, 951),
    "region": ("sky_tiles", "provider", "region_latency_ms", 85, 1740),
    "session": ("archive", "iam", "session_valid", 1, 0),
    "memory": ("stacker", "host", "oom_kills", 0, 3),
    "gateway": ("weather", "gateway", "http_status", 204, 503),
    "quality": ("photometry", "profiler", "out_of_range_count", 0, 19),
    "library": ("renderer", "runtime", "library_major", 6, 7),
}
CASES = (*PROBES, "incomplete", "contradiction", "quiet", "demand", "concurrent")
# Service-side event captured separately from the monitoring snapshot.
ERRORS = {
    "schedule": ("PREREQUISITE_BLOCKED", 3, 4), "catalog": ("TYPE_CHECK_REJECTED", 2, 0),
    "join": ("JOIN_CARDINALITY_REJECTED", 951, 317), "region": ("REGION_TIMEOUT", 1740, 85),
    "session": ("SESSION_REJECTED", 0, 1), "memory": ("OOM_TERMINATED", 3, 0),
    "gateway": ("HTTP_REQUEST_REJECTED", 503, 204), "quality": ("RANGE_CHECK_REJECTED", 19, 0),
    "library": ("INCOMPATIBLE_LIBRARY", 7, 6),
}
STAMP = "2026-11-08T03:14:"


def make_case(path, case):
    """Write raw measurements, separate failure events and a downstream signal."""
    path.mkdir()
    batch = path.name
    if case == "demand":
        # A planetarium's low ticket receipts reconcile to the till and ledger.
        data = convert(dict(batch_id=batch, timestamp=STAMP+"32Z",
                            steps=[dict(component="till", status="SUCCESS"),
                                   dict(component="ledger", status="SUCCESS", upstream=["till"])],
                            signal=dict(component="ledger", metric="revenue_drop", rule="min",
                                        observed=75, expected=150),
                            metrics=dict(fresh=True, report_rows=3, expected_rows=3,
                                         report_revenue=75, previous_revenue=250),
                            manifest=dict(expected_rows=3, source_revenue=75)))
        (path / "source.csv").write_text("ticket,amount\na,20\nb,30\nc,25\n")
    else:
        nodes, logs, readings = [], [], []
        faults = ["session", "memory"] if case == "concurrent" else [case]
        for key in faults:
            node, kind, field, normal, current = PROBES.get(key, PROBES["gateway"])
            nodes.append(dict(component=node, status={"quiet": "SUCCESS", "incomplete": "UNKNOWN"}.get(case, "FAILED")))
            if case == "quiet":
                continue
            readings.append(dict(component=node, timestamp=STAMP+"17Z", source_kind=kind,
                                 baseline={field: normal}, reading={field: current}))
            if case == "contradiction":
                readings.append(dict(readings[-1], reading={field: normal}))
            if case != "incomplete":
                event = dict(component=node, timestamp=STAMP+"20Z", event="failed")
                if key in ERRORS:
                    event["error_type"], event["measured"], event["limit_value"] = ERRORS[key]
                logs.append(event)
        nodes.append(dict(component="sky_map", upstream=[s["component"] for s in nodes],
                          status="SUCCESS" if case == "quiet" else "SKIPPED"))
        data = convert(dict(batch_id=batch, timestamp=STAMP+"32Z", steps=nodes,
                            signal=dict(component="sky_map", metric="tiles_published", rule="min",
                                        expected=48, observed=48 if case == "quiet" else 0),
                            observations=readings, logs=logs))
        data["metrics"] = dict(batch_id=batch, fresh=case == "quiet", expected_rows=48,
                               report_rows=48 if case == "quiet" else 0)
    data["report"] = dict(batch_id=batch, row_count=data["metrics"]["report_rows"])
    if case == "demand":
        data["config"]["data_contract"] = {"aggregation": "sum_amount"}
        data["report"]["revenue"] = 75
    for kind, value in data.items():
        target = path / FILES[kind]
        if kind == "logs":
            target.write_text("".join(json.dumps(row)+"\n" for row in value))
        else:
            write_json(target, value)


def overview(rows, totals):
    cards = []
    for row in rows:
        folder = escape(row["report"])
        links = " · ".join(f'<a href="{folder}/{file}">{title}</a>' for title, file in
                           (("Review", "review.html"), ("JSON", "diagnosis.json"),
                            ("Trace", "trace.json"), ("Usage", "usage.json")))
        cards.append(f"""<section><small>{escape(row['decision'].replace('_',' ').upper())}</small>
            <h2>{escape(row['case'].title())}</h2>
            <p>{escape(row['component'] or 'No unique component')} · {escape(row['confidence'])} confidence</p>
            {links}</section>""")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>AgentTrace | Practice reviews</title>
    <style>{(ROOT/'dashboard.css').read_text(encoding='utf8')}
    .cases{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(300px,100%),1fr));gap:12px}}</style>
    <main><small>AgentTrace · LEVEL 01</small><h1>Practice reviews</h1>
    <p>{len(rows)} synthetic cases · Deterministic mode · {totals['tool_calls']} tool calls ·
    {totals['model_calls']} model calls · <a href="manifest.json">Usage manifest</a></p>
    <div class="cases">{''.join(cards)}</div></main></html>"""


def run(root, cases):
    session = start_session(root / "runtime")
    reports = root / "reports"
    output = reports / ("practice-" + session.name)
    output.mkdir(parents=True)
    rows = []
    for case in cases:
        bundle = session / uuid4().hex[:12]
        make_case(bundle, case)
        package = investigate(bundle)
        dest = save(package, reports, bundle)
        write_json(session.parent / "latest.json", dict(session=session.name, run=bundle.name))
        rows.append(dict(case=case, report=dest.name, decision=package["decision"],
                         component=package["diagnosis"]["first_affected_component"],
                         confidence=package["diagnosis"]["confidence"], usage=package["usage"]))
        print(case, package["decision"], package["diagnosis"]["what_went_wrong"], dest.name)
    totals = {key: round(sum(row["usage"][key] for row in rows), 3)
              for key in ("tool_calls", "model_calls", "input_tokens", "output_tokens", "wall_seconds")}
    write_json(output / "manifest.json", dict(python=platform.python_version(), totals=totals, cases=rows))
    with ZipFile(output / "practice.zip", "x", ZIP_DEFLATED) as archive:
        archive.writestr("index.html", overview(rows, totals))
        archive.write(output / "manifest.json", "manifest.json")
        for row in rows:
            for name in ("diagnosis.json", "review.html", "usage.json", "trace.json"):
                archive.write(reports / row["report"] / name, row["report"] + "/" + name)
    print("Practice export:", output / "practice.zip")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--serve", action="store_true")
    args = parser.parse_args()
    run(ROOT, [args.case] if args.case else CASES)
    if args.serve:
        from dashboard import serve
        serve()
