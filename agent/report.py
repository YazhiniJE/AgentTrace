
"""Render the same JSON package as an expandable, static review page."""

import json
from html import escape
from pathlib import Path
from uuid import uuid4

from .plain import facts, plain_claim


def render(package, *, inline=False):

    def text(value):
        return escape(str(value if value is not None else "Unknown"))

    descriptions = facts(package["evidence"])

    def links(ids):
        return " ".join(
            f'<a href="#{text(e)}">{text(descriptions.get(e, "View record"))}</a>'
            for e in ids
        ) or "No direct citations for this item"

    def section(title, body):
        return f"<details><summary>{text(title)}</summary>{body}</details>"

    def items(xs, formatter):
        if not xs:
            return "<p>None recorded.</p>"
        return "<ul>" + "".join(
            "<li>" + formatter(x) + "</li>" for x in xs
        ) + "</ul>"

    d = package["diagnosis"]
    incidents = package["incident"]

    evidence = "".join(
        f'<article id="{text(e["id"])}">'
        f'<h3>{text(e["id"])} · {text(e["source"])} · record {text(e["record"])}</h3>'
        f'<p class="muted">Source SHA-256: {text(e["sha256"])}</p>'
        f'<pre>{text(json.dumps(e["data"], indent=2, ensure_ascii=False))}</pre>'
        '</article>'
        for e in package["evidence"]
    )

    confidence_label = d["confidence"]

    if "confidence_score" in d:
        confidence_label += f" ({d['confidence_score']}/100)"

    tentative = (
        "<p>Tentative hypothesis: " + text(d["tentative_cause"]) + "</p>"
        if d.get("tentative_cause") else ""
    )

    heading = f"""
    <div class="top">
        <span>LEVEL 01 · DIAGNOSIS</span>
        <span>{text(package["review"]["status"].replace("_", " "))}</span>
    </div>
    <h1>Incident investigation</h1>
    <p>{text(package["usage"]["mode"])} ·
    {len(package["evidence"])} evidence records ·
    {text(package["usage"].get("tool_calls"))} tool calls</p>
    <div class="cards">
        <div><small>Decision</small><b>{text(package["decision"].replace("_", " "))}</b></div>
        <div><small>Severity</small><b>{text(package["severity"])}</b></div>
        <div><small>Confidence</small><b>{text(confidence_label)}</b></div>
    </div>
    """

    summary = f"""
    <section>
        <h2>What went wrong</h2>
        <p class="lead">{text(d["what_went_wrong"])}</p>
        <p>{links(d["evidence_ids"])}</p>
        {tentative}
        <div class="cols">
            <div><small>Signal component</small><b>{text(incidents["affected_component"])}</b></div>
            <div><small>First affected component</small><b>{text(d["first_affected_component"])}</b></div>
            <div><small>Failure domain</small><b>{text(d["domain"])}</b></div>
        </div>
        <p>{text(package["severity_justification"]["claim"])}
        · {links(package["severity_justification"]["evidence_ids"])}</p>
    </section>
    <section>
        <h2>What remains unknown</h2>
        {items(d["missing_evidence"], text)}
    </section>
    <p class="gate">Read-only investigation · no changes applied · remediation requires separate approval.</p>
    """

    if package.get("conflicts"):
        summary += (
            "<section><h2>Evidence conflicts and competing causes</h2>"
            + items(
                package["conflicts"],
                lambda c: text(c["claim"]) + " · "
                + links(c["evidence_ids"]) + "<br>" + text(c["verify"])
            )
            + "</section>"
        )

    if package.get("replay"):
        replay = package["replay"]

        summary += (
            "<section><h2>Isolated counterfactual replay</h2>"
            + links(replay["evidence_ids"])
        )

        summary += items(
            replay["trials"],
            lambda t: text(", ".join(t["reset"]) or "Observed")
            + " → " + text(t["outcome"])
            + " · " + text(t["rows"]) + " rows"
        )

        summary += (
            "<b>Changes that restored output with no redundant resets</b>"
            + items(
                replay["minimal_restoring_sets"],
                lambda group: text(" + ".join(group))
            )
            + "<p>" + text(replay["limitation"]) + "</p></section>"
        )

    # FixRank and CRT results
    remediation_html = ""

    recommendations = package.get("remediation_recommendations", [])

    if recommendations:
        remediation_html += (
            "<section><h2>FixRank Recommendations</h2><ul>"
        )

        for item in recommendations:
            remediation_html += (
                "<li><b>" + text(item.get("fix"))
                + "</b> — Model score: "
                + text(item.get("success_probability"))
                + "%</li>"
            )

        remediation_html += "</ul></section>"

    # CRT candidate comparison
    crt_results = package.get("crt_results", [])

    if crt_results:
        remediation_html += (
            "<section><h2>CRT Candidate Comparison</h2>"
            "<table><tr>"
            "<th>Candidate</th>"
            "<th>Status</th>"
            "<th>Invalid values</th>"
            "<th>Missing field</th>"
            "<th>Rows preserved</th>"
            "</tr>"
        )

        for result in crt_results:
            remediation_html += (
                "<tr><td>" + text(result.get("fix"))
                + "</td><td>" + text(result.get("status"))
                + "</td><td>" + text(result.get("invalid_values"))
                + "</td><td>" + text(result.get("missing_field"))
                + "</td><td>" + text(result.get("rows_preserved"))
                + "</td></tr>"
            )

        remediation_html += (
            "</table>"
            "<p>Tests run in isolated temporary copies. "
            "No production remediation was executed.</p></section>"
        )

    # CRT risk assessment and human approval
    risk = package.get("crt_risk_assessment")

    if risk:
        remediation_html += (
            "<section><h2>CRT Risk Assessment</h2>"
            "<p><b>Selected candidate:</b> "
            + text(risk.get("selected_fix"))
            + "</p><p><b>Risk level:</b> "
            + text(risk.get("risk_level"))
            + "</p><p><b>Reason:</b> "
            + text(risk.get("reason"))
            + "</p><p><b>Human approval required:</b> "
            + text(risk.get("human_approval_required"))
            + "</p><p><b>Production execution:</b> "
            + text(risk.get("production_execution"))
            + "</p></section>"
        )

    # Existing investigation sections
    sections = {
        "signals": section(
            "Abnormal signals",
            items(
                incidents["signals"],
                lambda a: text(a.get("metric", "unknown_signal"))
                + " · observed " + text(a.get("observed"))
                + " · expected " + text(a.get("expected"))
            )
            + "<p>" + links(incidents["evidence_ids"]) + "</p>"
        ),

        "chain": section(
            "Causal chain",
            items(
                d["causal_chain"],
                lambda c: text(c["claim"]) + " — "
                + links(c["evidence_ids"])
            )
        ),

        "timeline": section(
            "Timeline",
            items(
                package["timeline"],
                lambda t: text(t["timestamp"]) + " · "
                + text(t["component"]) + " · "
                + text(t["event"]) + " — "
                + links(t["evidence_ids"])
            )
        ),

        "hypotheses": section(
            "Hypotheses",
            items(
                package["hypotheses"],
                lambda h: "<b>" + text(h["status"]) + "</b> — "
                + text(plain_claim(h["hypothesis"]))
                + (
                    "<br>" + text(plain_claim(h["reason"]))
                    if h.get("reason") else ""
                )
                + "<br>" + links(h["evidence_ids"])
            )
        ),

        "impact": section(
            "Dependency and potential impact",
            f"<p>Upstream: {text(', '.join(package['dependencies']['upstream_of_signal']))}</p>"
            f"<p>Potential downstream: {text(', '.join(package['dependencies']['potential_downstream_of_first_component']))}</p>"
            f"<p>{text(package['dependencies']['note'])} · "
            f"{links(package['dependencies']['evidence_ids'])}</p>"
        ),

        "ledger": section(
            "Evidence ledger",
            evidence or "<p>No evidence retrieved.</p>"
        ),

        "usage": section(
            "Guardrails and usage",
            "<pre>" + text(json.dumps({
                "guardrails": package["guardrails"],
                "usage": package["usage"]
            }, indent=2)) + "</pre>"
        ),

        "trace": section(
            "Auditable execution trace",
            "<pre>" + text(json.dumps(package["trace"], indent=2)) + "</pre>"
        ),
    }

    if inline:
        impact = package["observed_impact"]

        affected = (
            f"<p>Failed · {text(', '.join(impact['failed']) or 'None recorded')}<br>"
            f"Skipped · {text(', '.join(impact['skipped']) or 'None recorded')} "
            f"{links(impact['evidence_ids'])}</p>"
        )

        basis = (
            f"<p><b>Confidence</b> · {text(confidence_label)}. "
            f"{text(d['confidence_basis'])}</p>"
        )

        return (
            section(
                "Impact and supporting records",
                affected + sections["signals"]
                + sections["chain"] + sections["impact"]
            )
            + section("Diagnosis and uncertainty", summary + basis)
            + '<div data-activity>'
            + sections["timeline"]
            + section(
                "Technical details",
                sections["usage"] + sections["trace"]
            )
            + '</div>'
        )

    return (
        """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Incident investigation</title>
<style>
*{box-sizing:border-box}
body{font-family:system-ui,sans-serif;background:#eef2f6;color:#162a3b;margin:0}
main{max-width:1040px;margin:auto;padding:32px}
h1{font-size:32px;margin:12px 0 22px}
h2{font-size:19px;margin:0 0 14px}
.top{display:flex;justify-content:space-between;gap:16px;color:#4b6176;font-size:12px;text-transform:uppercase;letter-spacing:.8px}
.cards,.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
.cards div,section,details{background:white;border:1px solid #d7e0e8;border-radius:12px;padding:18px;margin-bottom:14px}
table{width:100%;border-collapse:collapse;margin-top:12px}
th,td{padding:10px;border:1px solid #d7e0e8;text-align:left}
th{background:#f2f5f8}
small{display:block;color:#4b6176}
b{display:block;margin-top:5px}
.lead{font-size:20px;font-weight:600}
.muted{font-size:12px;color:#526477}
article:target{background:#fff5d6;outline:3px solid #b58412;scroll-margin-top:16px}
main{overflow-wrap:anywhere}
details summary{font-weight:650;cursor:pointer}
details article{border-top:1px solid #d7e0e8;padding-top:10px}
pre{background:#f2f5f8;white-space:pre-wrap;overflow-wrap:anywhere;padding:12px;border-radius:6px}
a{color:#12668a}
li{margin:8px 0}
p{line-height:1.55}
.gate{border-left:4px solid #0d7281;padding:10px 14px;background:#dcefed}
@media(max-width:600px){main{padding:18px}.top{flex-direction:column}}
</style>
</head>
<body><main>"""
        + heading
        + summary
        + remediation_html
        + "".join(sections.values())
        + "</main></body></html>"
    )


def save(package, output, bundle):
    root = Path(output).resolve()
    source = Path(bundle).resolve()

    if (
        root == source
        or root.is_relative_to(source)
        or (
            (source.parent / "warehouse.sqlite3").exists()
            and root.is_relative_to(source.parent)
        )
    ):
        raise ValueError(
            "Report output must be outside the incident bundle/session"
        )

    root.mkdir(parents=True, exist_ok=True)

    destination = root / ("diagnosis-" + uuid4().hex[:12])
    destination.mkdir(exist_ok=False)

    (destination / "diagnosis.json").write_text(
        json.dumps(package, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8"
    )

    (destination / "review.html").write_text(
        render(package),
        encoding="utf-8"
    )

    (destination / "trace.json").write_text(
        json.dumps(package["trace"], indent=2) + "\n",
        encoding="utf-8"
    )

    (destination / "usage.json").write_text(
        json.dumps(package["usage"], indent=2) + "\n",
        encoding="utf-8"
    )

    from .monitor import publish
    publish(source, destination, package)

    return destination
