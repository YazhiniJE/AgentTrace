"""Read-only local dashboard + JSON endpoint; no framework installation needed."""
from html import escape
from urllib.parse import urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from agent.evidence import EvidenceStore, latest_bundle

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime"


def latest(runtime=RUNTIME):
    pointer = Path(runtime) / "latest.json"
    if not pointer.exists() and not pointer.is_symlink():
        return None
    store = EvidenceStore(latest_bundle(runtime))
    for name in ("run", "metrics", "report", "alerts"):
        if not store.read(name) and name != "alerts":
            raise ValueError("Missing or invalid dashboard evidence")
    data = {name: store.first(name) for name in ("run", "metrics", "report")}
    if not {"batch_id", "ended_at"} <= data["run"].keys() or not {
            "fresh", "report_rows", "expected_rows"} <= data["metrics"].keys():
        raise ValueError("Incomplete dashboard evidence")
    data["alerts"] = store.data("alerts")
    return data


def render(data):
    if data is None:
        content = "<h2>No batches yet</h2><p>Run <code>python main.py demo</code> in another terminal.</p>"
    else:
        m, r = data["metrics"], data["run"]
        esc = lambda x: escape(str(x))
        status = "Report fresh" if m["fresh"] else "Report stale"
        alerts = "".join(
            f"<li><strong>{esc(a.get('metric', 'signal'))}</strong> — {esc(a['component'])}</li>"
            for a in data["alerts"]) or "<li>No alerts in this batch</li>"
        steps = "".join(f"<tr><td>{esc(s['component'])}</td><td>{esc(s['status'])}</td></tr>"
                        for s in r["steps"])
        summary = (f"<small>Revenue</small><strong>₹{m['report_revenue']:,}</strong>"
                   if "report_revenue" in m else
                   f"<small>Successful steps</small><strong>{sum(s['status']=='SUCCESS' for s in r['steps'])}</strong>")
        content = f"""
        <p class="meta">{esc(r['batch_id'])} · {esc(r['ended_at'])}</p>
        <div class="summary"><div>{summary}</div>
        <div><small>Report rows / expected</small><strong>{m['report_rows']} / {m['expected_rows']}</strong></div>
        <div><small>Freshness</small><strong>{status}</strong></div></div>
        <section><h2>Pipeline · {esc(r['status'])}</h2><table>{steps}</table></section>
        <section><h2>Abnormal signals ({len(data['alerts'])})</h2><ul>{alerts}</ul></section>
        <p class="meta">Signals are observations, not root cause diagnoses.</p>
        <a href="/api/latest">View current evidence as JSON</a>"""
    title = "Commerce pipeline monitor" if data and "report_revenue" in data["metrics"] else "Workload monitor"
    return """<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="refresh" content="4"><title>""" + title + """</title>
    <style>
    *{box-sizing:border-box} body{font-family:system-ui,sans-serif;background:#f2f5f8;color:#172b3a;margin:0}
    main{max-width:1000px;margin:auto;padding:32px} h1{font-size:28px;letter-spacing:-.5px}
    h2{font-size:18px} .meta,small{color:#516578} .summary{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:16px}
    .summary div,section{background:white;border:1px solid #d9e2eb;border-radius:12px;padding:20px}
    .summary strong{display:block;font-size:24px;margin-top:7px} section{margin:16px 0}
    table{width:100%;border-collapse:collapse}td{padding:12px;border-bottom:1px solid #d9e2eb}
    li{margin:10px 0} a{color:#095d93} code{background:#e5eaf0;padding:3px}
    </style></head><body><main><h1>""" + title + """</h1>""" + content + "</main></body></html>"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path not in ("/", "/api/latest"):
            self.send_error(404)
            return
        try:
            data = latest()
            if path == "/api/latest":
                body = json.dumps(data).encode("utf-8")
                content_type = "application/json"
            else:
                body = render(data).encode("utf-8")
                content_type = "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (OSError, ValueError, KeyError, RecursionError):
            self.send_error(503, "Evidence not available")


if __name__ == "__main__":
    print("Dashboard: http://127.0.0.1:8088", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8088), Handler).serve_forever()
