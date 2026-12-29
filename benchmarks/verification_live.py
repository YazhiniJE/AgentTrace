"""Run local verification with fresh telemetry. Keep the answer key out of the graph."""
import argparse
import json
import secrets
import tempfile
import time
from pathlib import Path

import dashboard
import showcase
from agent.evidence import FILES
from agent.llm_graph import investigate_llm, ModelFailure
from agent.stream import convert
from main import start_session, run_batch


def fresh_cases():
    """New topologies and controls generated without using the practice writer."""
    rng = secrets.SystemRandom()
    cases = []
    for name, source, field, limit, value, code, control in [
        ("dispatch", "provider", "region_latency_ms", 600, rng.randrange(700, 5000), "REGION_TIMEOUT", "match"),
        ("calibration", "profiler", "out_of_range_count", 4, rng.randrange(8, 80), "RANGE_CHECK_REJECTED", "mismatch"),
        ("water_meter", "catalog", "type_conflicts", 0, rng.randrange(3, 16), "TYPE_CHECK_REJECTED", "match"),
        ("transit", "gateway", "http_status", 200, 502, "HTTP_REQUEST_REJECTED", "late"),
    ]:
        node = name + "_" + secrets.token_hex(3)
        key = secrets.token_hex(5)
        prefix = "2026-09-11T10:08:"
        event = dict(component=node, event="failed", timestamp=prefix+"21Z",
                     error_type=code, measured=value + int(control == "mismatch"), limit_value=limit)
        snapshot = dict(batch_id="run_"+key, timestamp=prefix+"50Z",
            steps=[dict(component="intake",status="SUCCESS"),
                   dict(component=node,status="FAILED", upstream=["intake"]),
                   dict(component="dashboard",status="SKIPPED",upstream=[node])],
            signal=dict(component="dashboard", metric="updates", observed=0, expected=1, rule="min"),
            observations=[dict(component=node, source_kind=source,
                timestamp=prefix+("28Z" if control=="late" else "16Z"),
                baseline={field:limit}, reading={field:value})],
            logs=[dict(component="intake",event="completed",timestamp=prefix+"02Z"),event],
            metrics=dict(fresh=False, report_rows=0, expected_rows=1))
        cases.append((key, snapshot, node if control=="match" else None))
    rng.shuffle(cases)
    return cases


def investigate(case, snapshot):
    if snapshot is None and case != "schema":
        return dashboard.run_demo(case, ollama=True, progress=lambda event: None)["investigation"]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        if snapshot is None:
            session = start_session(root)
            run_batch(session, 1, "normal")
            bundle = Path(run_batch(session, 2, "schema")["run"])
        else:
            bundle = root / "sample"
            bundle.mkdir()
            for kind, data in convert(snapshot).items():
                body = "".join(json.dumps(x)+"\n" for x in data) if kind=="logs" else json.dumps(data)
                (bundle/FILES[kind]).write_text(body)
        return investigate_llm(bundle, dashboard.OLLAMA_MODEL, allow_fallback=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--group", choices=("all","practice","fresh","schema"), default="all")
    parser.add_argument("--cases", nargs="+", choices=(*showcase.CASES, "schema"),
                        help="Run only these named cases in order, overriding --group")
    args = parser.parse_args()
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    tasks = {}
    if args.group in ("all","practice"):
        tasks.update(dict.fromkeys(showcase.CASES))
    if args.group in ("all","schema"):
        tasks["schema"] = None
    if args.cases:
        tasks = dict.fromkeys(args.cases)
    elif args.group in ("all","fresh"):
        cases = fresh_cases()
        (out/"key.json").write_text(json.dumps({k:v for k,_,v in cases}, indent=2))
        tasks.update({k:s for k,s,_ in cases})
    for case, snapshot in tasks.items():
        start = time.monotonic()
        try:
            result = investigate(case, snapshot)
            usage = result["usage"]
            if (usage["mode"] != "langgraph_llm" or usage["test_model_injected"]
                    or usage["external_services"] or (case != "quiet" and not usage["model_calls"] and result.get("status") != "timeout")):
                raise RuntimeError("Unexpected inference path")
            result["blocked_requests"] = sum(
                flag["kind"] in ("blocked_tool_arguments", "blocked_tool_request")
                for flag in result["guardrails"]["flags"])
        except ModelFailure as exc:
            result = dict(error=str(exc))
        result["elapsed"] = round(time.monotonic()-start, 3)
        (out/(case+".json")).write_text(json.dumps(result, indent=2))
        print(case, result.get("status", "error" if "error" in result else "complete"), result.get("decision",result.get("error")), result["elapsed"], flush=True)


if __name__ == "__main__":
    main()
