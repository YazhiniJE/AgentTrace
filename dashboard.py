"""Local read-only monitor for completed batches and their published reviews."""
import hashlib
import json
import time
from datetime import datetime
from tempfile import TemporaryDirectory
from threading import Lock
from functools import lru_cache
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from agent.evidence import EvidenceStore, latest_bundle
from agent.monitor import lookup
from agent.publication import publication_issue
from agent.plain import facts as evidence_facts
from showcase import CASES
from agent.report import render as review

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime"
OLLAMA_MODEL = "qwen2.5:7b"
model_busy = Lock()


def latest(runtime=RUNTIME, reports=None):
    pointer = Path(runtime) / "latest.json"
    if not pointer.exists() and not pointer.is_symlink():
        return None
    bundle = latest_bundle(runtime)
    data = read_batch(bundle)
    try:
        data["investigation"] = lookup(bundle, reports or Path(runtime).parent / "reports")
    except (ValueError, TypeError, KeyError, OSError, RecursionError):
        data["investigation"] = None
        data["review_unavailable"] = True
    return data


def read_batch(bundle):
    store = EvidenceStore(bundle)
    for name in ("run", "metrics", "report", "alerts"):
        if not store.read(name) and name != "alerts":
            raise ValueError("Missing or invalid dashboard evidence")
    data = {name: store.first(name) for name in ("run", "metrics", "report")}
    if not {"batch_id", "ended_at"} <= data["run"].keys() or not {
            "fresh", "report_rows", "expected_rows"} <= data["metrics"].keys():
        raise ValueError("Incomplete dashboard evidence")
    if data["metrics"]["fresh"]:
        for kind in ("config", "source", "manifest"):
            store.read(kind)
        data["publication_issue"] = publication_issue(store)
    data["alerts"] = store.data("alerts")
    batch = data["run"]["batch_id"]
    if any(row.get("batch_id", batch) != batch for row in [data["metrics"], *data["alerts"]]):
        raise ValueError("Mixed batches")
    return data


def esc(value):
    return escape(str(value)) if value is not None else "Unknown"


def version(package):
    return hashlib.sha256(json.dumps(package, sort_keys=True).encode()).hexdigest()[:20]


# Translate measured conditions only after the investigator has selected evidence.
READINGS = {
    "elapsed_seconds": "A task took too long",
    "completed_predecessors": "An earlier task did not finish",
    "scheduled_starts": "A scheduled task did not start",
    "renamed_fields": "A column name changed",
    "type_conflicts": "Some values were in the wrong format",
    "missing_fields": "Required information was missing",
    "statement_valid": "The database could not read a request",
    "joined_rows": "Combining records gave an unexpected count",
    "aggregate_total": "The calculated total differed from the expected total",
    "bigquery_status": "The cloud database returned an error",
    "available_slots": "The cloud service had less capacity than expected",
    "region_latency_ms": "The cloud service responded slowly",
    "write_granted": "Permission to save data was denied",
    "session_valid": "A sign-in was no longer valid",
    "tcp_handshake_ms": "A connection took too long",
    "free_mb": "Storage space was low",
    "oom_kills": "A task ran out of memory",
    "worker_pool_size": "Fewer workers were available than expected",
    "http_status": "A connected service returned an error",
    "response_ms": "A connected service responded slowly",
    "duplicate_keys": "Some records appeared more than once",
    "null_count": "Some values were missing",
    "out_of_range_count": "Some values were outside the expected range",
    "uncaught_exceptions": "The application encountered an unexpected error",
    "library_major": "A software version differed from the expected version",
    "unit_total": "The application calculated an unexpected total",
}


def explanation(package):
    diagnosis = package["diagnosis"]
    conflicts = package.get("conflicts", [])
    if any(c["kind"] != "alternatives" for c in conflicts):
        return "The records disagree, so the cause is still unclear."
    if conflicts:
        ids = {i for c in conflicts for i in c["evidence_ids"]}
    elif diagnosis["first_affected_component"]:
        ids = set(diagnosis["evidence_ids"])
    else:
        return "There is not enough information to confirm the cause."
    facts = []
    for entry in package["evidence"]:
        if entry["id"] in ids and entry["source"] == "observations.json":
            key = entry["data"].get("comparison", {}).get("attribute")
            if key in READINGS and READINGS[key] not in facts:
                facts.append(READINGS[key])
    if conflicts:
        if len(facts) == 2:
            return f"{facts[0]}. {facts[1]}. Either could be the cause."
        return "Several issues were found. We cannot tell which caused the problem."
    if facts:
        return facts[0] + "." + (" The cause is still uncertain." if diagnosis["confidence"] == "low" else "")
    for h in package["hypotheses"]:
        if h.get("status") == "supported" and h.get("cause") == diagnosis["what_went_wrong"]:
            return {
                "schema": "The incoming data was missing required information.",
                "delivery": "An expected file did not arrive.",
                "quality": "Some records did not meet the required checks.",
                "count": "The number of records received differed from the number promised.",
            }.get(h["id"], "The team needs to check the affected step.")
    component = str(diagnosis["first_affected_component"]).replace("_", " ")
    return f"The first problem appeared in the {component} step."


def summary(data):
    if not data:
        return "waiting", "Waiting for data", "No updates yet", "", "The first result will appear here automatically."
    m = data["metrics"]
    package = data.get("investigation")
    decision = package and package["decision"]
    signals = (package and package["incident"]["signals"]) or data["alerts"]
    signal = signals[0] if signals else {}
    target = signal.get("component", "report").replace("_", " ")
    if data.get("publication_issue") and (not signals or decision == "technical_false_alarm"):
        return ("waiting", "Verification required", "Output could not be verified",
                data["publication_issue"], "Check the source and published batch before clearing this update.")
    if decision == "technical_false_alarm":
        return ("good", "False alarm", "The sales report is correct",
                "Sales fell, and the figures match the original records.", "No technical action is needed.")
    if not signals and m["fresh"] and data["run"]["status"] == "SUCCESS" and m["report_rows"] == m["expected_rows"]:
        return ("good", "All clear", "The update is complete",
                f"All {m['report_rows']:,} expected records are present.", "No action is needed.")
    if not m["fresh"]:
        headline = f"The {target} did not update"
    elif m["report_rows"] != m["expected_rows"]:
        headline = "The record count is unexpected"
    else:
        headline = f"The {target} needs a check"
    if (signal.get("metric") == "tiles_published" and signal.get("observed") == 0
            and isinstance(signal.get("expected"), (int, float)) and signal["expected"] > 0):
        impact = f"None of the {signal['expected']:,} map sections appeared."
    elif not m["fresh"]:
        impact = "The information on display may be out of date."
    elif m["report_rows"] != m["expected_rows"]:
        impact = f"The report shows {m['report_rows']:,} records. We expected {m['expected_rows']:,}."
    else:
        impact = "The latest result needs review."
    if data.get("review_unavailable"):
        reason = "The investigation could not be verified."
    elif not package:
        reason = "The cause is still unknown."
    else:
        reason = explanation(package)
    status = "Problem detected" if decision == "real_incident" else "Needs review"
    if package and package.get("conflicts"):
        action = "Wait for support to confirm the update before using it."
    elif not package or not package["diagnosis"]["first_affected_component"]:
        action = "Ask support to investigate before using this information."
    else:
        action = "Ask support to check the affected step before using the report."
    return "warn", status, headline, impact + " " + reason, action


CASE_LABELS = {case: f"Case {i:02d}" for i, case in enumerate(CASES, 1)}
CASE_NUMBERS = {f"{i:02d}": case for i, case in enumerate(CASES, 1)}


def run_demo(case, *, ollama=False, progress=None):
    """Recreate the same synthetic inputs for both modes, outside the live monitor."""
    from showcase import CASES, make_case
    from agent.workflow import investigate

    with TemporaryDirectory() as temp:
        bundle = Path(temp).resolve() / f"sample-{CASES.index(case)+1:02d}"
        make_case(bundle, case)
        data = read_batch(bundle)
        if ollama:
            from agent.llm_graph import investigate_llm
            data["investigation"] = investigate_llm(
                bundle, OLLAMA_MODEL, provider="local", seconds=120, allow_fallback=False, progress=progress)
        else:
            data["investigation"] = investigate(bundle)
        return data


@lru_cache(maxsize=1)
def demo_pages():
    return {case: case_view(run_demo(case), demo=True).encode() for case in CASE_LABELS}


def review_panel(package):
    d = package["diagnosis"]
    usage = package["usage"]
    source = usage.get("model_requested") or "No model"
    checks = package.get("conflicts", [])
    if package["decision"] in ("technical_false_alarm", "no_signal"):
        proposal = "No system change proposed. Confirm the next scheduled report matches its source."
        risk = "An unnecessary change could interrupt normal reporting."
    else:
        proposal = (checks[0]["verify"] if checks else
                    next(iter(d["missing_evidence"]), "Check the reported failure against the original records."))
        risk = "Acting on an unconfirmed cause could interrupt other work."
    return f"""
    <details><summary>Next steps and human review</summary>
    <p><b>Suggested check</b> · {esc(proposal)}</p>
    <p><b>Risk</b> · {risk}</p>
    <p><b>Verify</b> · Compare the next output with the original records. Confirm the update
    finished on time and the alert has cleared.</p>

    <p><b>Review status</b> · {esc(package['review']['status'].replace('_',' '))}</p>
    </details>
    <details><summary>Usage and downloads</summary>
    <p>{esc(source)} · {esc(usage.get('tool_calls'))} tool calls
    {f" · {esc(usage.get('input_tokens'))} input tokens · {esc(usage.get('output_tokens'))} output tokens" if usage.get("model_calls") else ""}</p>
    <nav>{''.join(f'<button data-file="{key}">{label}</button>' for key, label in
    (("diagnosis","Diagnosis JSON"), ("trace","Trace"), ("usage","Usage")))}</nav>
    <template id="facts">{esc(json.dumps(evidence_facts(package["evidence"])))}</template>
    <template id="package">{esc(json.dumps(package, ensure_ascii=False))}</template></details>"""


def case_view(data, demo=False):
    tone, status, headline, description, action = summary(data)
    package = data and data.get("investigation")
    icon = {"warn": "!", "good": "✓", "waiting": "…"}[tone]
    stamp = ""
    facts = ""
    details = ""
    if data:
        when = datetime.fromisoformat(data["run"]["ended_at"]).astimezone()
        stamp = ("Demo · " if demo else "Last run · ") + when.strftime("%d %b %Y, %H:%M %Z")
    if package:
        d = package["diagnosis"]
        node = d["first_affected_component"]
        normal = package["decision"] in ("technical_false_alarm", "no_signal")
        location = "None" if normal else str(node).replace("_", " ") if node else "Unconfirmed"
        confidence = "—" if package["decision"] == "no_signal" else d["confidence"]
        facts = f"""<dl><div><dt>Severity</dt><dd>{esc(package['severity'])}</dd></div>
        <div><dt>Confidence</dt><dd>{esc(confidence)}</dd></div>
        <div><dt>First affected</dt><dd>{esc(location)}</dd></div></dl>"""
        details = review(package, inline=True) + review_panel(package)
    return f"""<section class="card {tone}"><div class="status"><span aria-hidden="true">{icon}</span>{status}</div>
    <h1>{esc(headline)}</h1><p>{esc(description)}</p>{facts}
    <div class="next"><h2>Next step</h2>{esc(action)}</div></section>
    <div class="panels">{details}</div>
    <footer><span>{esc(stamp)}</span><span>No changes applied</span></footer>"""


def render(data, *, landing=False):
    options = "".join(f'<option value="{i:02d}" data-legacy="{key}">{esc(label)}</option>'
                      for i, (key, label) in enumerate(CASE_LABELS.items(), 1))
    shell = (ROOT / "dashboard.html").read_text(encoding="utf8")
    return (shell.replace("<!--styles-->", (ROOT / "dashboard.css").read_text(encoding="utf8"))
            .replace("<!--options-->", options)
            .replace("<!--result-->", "" if landing else case_view(data)))


def technical_review(package, url):
    links = "".join(f'<a href="{url}/{name}.json">{title}</a>' for name, title in
                    (("diagnosis", "Diagnosis JSON"), ("trace", "Trace"), ("usage", "Usage")))
    nav = f'<nav><a href="/">← Update status</a>{links}<a href="/api/latest">Latest snapshot</a></nav>'
    return review(package).replace("<main>", "<main>" + nav, 1).replace(
        "</style>", "nav{display:flex;gap:16px;flex-wrap:wrap;margin-bottom:24px}</style>", 1)


class Handler(BaseHTTPRequestHandler):
    disable_nagle_algorithm = True

    def do_POST(self):
        # Only the local dashboard may start inference, on built-in examples only.
        host = self.headers.get("Host")
        if (host not in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
                or self.headers.get("Origin") != "http://" + host
                or self.headers.get("X-Demo-Run") != "ollama"):
            return self.send_error(403)
        case = self.path.removeprefix("/ollama/")
        case = CASE_NUMBERS.get(case, case)
        if not self.path.startswith("/ollama/") or case not in CASE_LABELS:
            return self.send_error(404)
        if not model_busy.acquire(blocking=False):
            return self.send_error(409, "Investigation in progress")
        stream = self.headers.get("Accept") == "application/x-ndjson"
        started = time.monotonic()

        def send(event):
            event["elapsed"] = round(time.monotonic() - started, 1)
            self.wfile.write((json.dumps(event) + "\n").encode())
            self.wfile.flush()

        try:
            if stream:
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Connection", "close")
                self.end_headers()
                send({"stage": "starting"})
            data = run_demo(case, ollama=True, progress=send if stream else None)
            usage = data["investigation"]["usage"]
            if usage["mode"] != "langgraph_llm" or usage.get("test_model_injected"):
                raise ValueError("Unexpected model mode")
            response = dict(html=case_view(data, demo=True), calls=usage["model_calls"],
                            model=OLLAMA_MODEL, seconds=usage["wall_seconds"])
            if stream:
                send({"stage": "complete", "result": response})
            else:
                self.respond(json.dumps(response).encode(), "application/json")
        except ConnectionError:
            return
        except Exception:
            # No raw exceptions, provider text or private paths on the event stream.
            if stream:
                try:
                    send({"stage": "failed"})
                except ConnectionError:
                    pass
            else:
                self.send_error(503, "Local investigation unavailable")
        finally:
            model_busy.release()

    def do_GET(self):
        path = urlsplit(self.path).path
        try:
            if path == "/dashboard.js":
                return self.respond((ROOT / "dashboard.js").read_bytes(), "text/javascript; charset=utf-8")
            if path.startswith("/case/") and path != "/case/live":
                case = CASE_NUMBERS.get(path[6:], path[6:])
                if case not in CASE_LABELS:
                    return self.send_error(404)
                return self.respond(demo_pages()[case], "text/html; charset=utf-8")
            if path == "/":
                return self.respond(render(None, landing=True).encode(), "text/html; charset=utf-8")
            data = latest()
            package = data and data.get("investigation")
            url = "/review/" + version(package) if package else None
            content_type = "text/html; charset=utf-8"
            if path == "/case/live":
                body = case_view(data).encode()
            elif path == url:
                body = technical_review(package, url).encode()
            elif path == "/api/latest":
                body = json.dumps(data).encode()
                content_type = "application/json"
            elif url and path in (url+"/diagnosis.json", url+"/trace.json", url+"/usage.json"):
                field = path.rsplit("/", 1)[1][:-5]
                body = json.dumps(package if field == "diagnosis" else package[field], indent=2).encode()
                content_type = "application/json"
            else:
                self.send_error(404, "Unknown route or superseded review")
                return
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            self.send_error(503, "Evidence not available")
            return
        self.respond(body, content_type)

    def respond(self, body, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)


def serve():
    demo_pages()
    print("Dashboard: http://127.0.0.1:8088", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8088), Handler).serve_forever()


if __name__ == "__main__":
    serve()
