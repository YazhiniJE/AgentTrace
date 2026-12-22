# IncidentIntelligence

AI-driven Incident Detection and Root Cause Analysis Agent (hackathon Level 01).

## Milestone 1 — reproducible data platform

This section describes the **test environment**, separate from the Level 01 agent documented below. A small e-commerce pipeline
produces real execution evidence from synthetic orders. The investigator consumes abnormal signals and investigate the evidence using read-only tools.

```text
Synthetic order source → Ingestion → Transformation → SQLite warehouse → Sales report
                                                                        |
                                                                  Monitoring alerts
                                                                        |
                                                         Future read-only RCA agent
```

No enterprise account, API key, Docker, Grafana or cloud service is required.
The starter uses Python 3.10+ and only the standard library.

## Run on Windows in VS Code

Open the repository folder in VS Code. In the integrated PowerShell terminal:

```powershell
python --version
python main.py demo --scenario schema
```

If your machine uses the Python launcher, replace `python` with `py`.
The demo runs two batches: a healthy baseline, then the selected scenario.
The default scenario is `schema`. Expected summary:

```text
Batch 1: SUCCESS | alerts: 0
Batch 2: FAILED | alerts: 1
  report_freshness: Sales report did not refresh for the scheduled batch
```

In another terminal:

```powershell
python dashboard.py
```

Open http://127.0.0.1:8088 in a browser. The dashboard refreshes every four seconds.
Its read-only JSON endpoint is http://127.0.0.1:8088/api/latest.
It binds to your own computer, not the public internet. Press Ctrl+C to stop it.

To watch continuously generated batches and a fault followed by recovery:

```powershell
python main.py live --scenario schema --interval 5 --cycles 6
```

This runs six batches, injecting the chosen scenario on batches 2 and 5.
Each invocation creates an isolated session so the original CSV and previous
sessions are preserved. No real services are disrupted.

## Controlled scenarios

| Scenario | What the simulator does | Observable signal |
|---|---|---|
| normal | Delivers normal orders | None |
| schema | Renames unit_price to price_per_unit | Report freshness alert after transformation fails |
| missing | Drops part of the delivered source | Row-count discrepancy, possible revenue drop, pipeline still succeeds |
| duplicate | Repeats an order ID | Report freshness alert |
| invalid_price | Sends a blank price | Report freshness alert |
| source_unavailable | Does not deliver the CSV | Report freshness alert after ingestion fails |
| demand_dip | Produces fewer genuine orders and delivers all of them | Revenue drop, with healthy pipeline and matching source counts |

The last scenario is a **technical false-alarm candidate**: the business signal
is real, but the pipeline itself is healthy. The future agent must distinguish
it from missing data. The monitor deliberately does not decide the root cause.

All scenarios work with `python main.py demo --scenario <name>`.

## Where the evidence is

```text
data/orders.csv               Original synthetic orders (never modified)
pipelines/ingestion.py        Reads delivered CSV and records observed schema
pipelines/transformation.py   Validates schema, types and IDs; computes revenue
pipelines/warehouse.py        Atomically loads a batch and reads report state
monitoring/platform.json      Expected schema, SLA rules and component lineage
monitoring/signals.py         Downstream signal detection
simulator/scenarios.py        Test-only fault injection
main.py                       Runs the batches, records evidence
dashboard.py                  Read-only dashboard and current JSON API
tests/test_platform.py        Automated regression tests
runtime/                      Generated data (not committed)
```

After running a demo, follow the printed evidence path. Each batch stores:

| File | Why an investigator needs it |
|---|---|
| alerts.json | Initial trigger; observation, timestamp, affected component, threshold/expected value |
| logs.jsonl | Actual execution events, timestamps and unique evidence IDs |
| run.json | Status and execution steps, including skipped stages |
| metrics.json | Counts, revenue, freshness, actual columns and duration |
| source_manifest.json | Independently generated expected count, source revenue and schema version |
| source.csv | Actual delivered source data; intentionally absent for source_unavailable |
| changes.json | Observed source contract version changes |
| platform.json | Snapshot of the expected schema, SLA and dependency graph |
| report.json | Last successfully loaded report and its batch ID |

The session's warehouse.sqlite3 contains the last successfully loaded data.
The latest.json pointer at runtime root identifies the latest completed batch.

### Why the schema example is useful

When the simulator renames a source column, ingestion can still read the file.
Transformation rejects the unexpected schema and the warehouse retains the
last healthy batch. The **alert only says that the report failed to refresh**.
The future agent must trace upstream and retrieve the logs, actual and expected
schemas, and change events to establish the reason. No diagnosis is embedded
in the alert. The report is stale, not falsely presented as a fresh revenue drop.

## Verify

```powershell
python -m unittest discover -s tests -v
```

The tests cover the healthy baseline, each fault, the genuine demand dip,
recovery, and dashboard evidence rendering.

## Level 01 investigation objectives

1. Read an individual alert from alerts.json or the read-only API.
2. Build restricted read-only tools to retrieve evidence by batch and component.
3. Validate the signal against SLA, source intent and downstream impact; classify
   real incident, false alarm or insufficient evidence. Group correlated alerts.
4. Generate hypotheses and retrieve evidence to test each one, tracing the
   dependency graph; record every investigation loop.
5. Produce an evidence-backed root cause report with timeline, domain, severity,
   first affected component, causal chain, confidence and missing evidence.

Never expose the test simulator or write-capable pipeline functions as agent
tools. Never use the selected scenario as an answer key. The future agent is
an advisor only; it cannot modify code, configuration, data or infrastructure.

### Limitations of this milestone

- This is a local synthetic batch platform, not an enterprise data platform.
- Its monitoring rules use the latest scheduled batch and the previous report
  for a simple baseline. Seasonal detection and richer SLA policy are future work.
- It has a local polling API, rather than a Grafana webhook or push integration.
- The simulator itself has no LLM, incident grouping, automated RCA or remediation; the separate Level 01 investigator is described below.
- Prices are whole INR for simplicity; this is not a production financial system.

---

## Milestone 2 — Level 01 incident investigation agent

The Level 01 workflow is now implemented as a **bounded, evidence-driven
investigator**. No remediation, approval execution, or write-capable investigation
tool exists. The human-readable diagnosis stops at engineer review.

### One-command end-to-end demo

Requires Python 3.10+ only. From the repository folder:

```powershell
python demo_level01.py --scenario schema
```

The separate simulator creates a normal baseline and then an abnormal batch.
The investigator receives only the new evidence directory, never the selected
scenario. Open the printed `review.html` in your browser; `diagnosis.json` is the
machine-readable counterpart. Each version is saved to a fresh report directory.

To compare a data defect with a genuine decrease in demand:

```powershell
python demo_level01.py --scenario missing
python demo_level01.py --scenario demand_dip
```

The first is a real technical incident. The second is a revenue anomaly but
not a demonstrated pipeline failure. The agent compares the independent source
manifest, delivered record count, run status, report freshness and revenue.

### Observe a continuously running platform

Terminal 1:

```powershell
python main.py live --scenario schema --interval 5 --cycles 6
```

Terminal 2:

```powershell
python investigate.py --watch
```

The watcher polls completed batch evidence, investigates batches with alerts,
and emits review packages. It also sees earlier completed bundles in the
runtime directory when started; in a demo use a clean/new runtime directory
or select an exact bundle. Press Ctrl+C to stop. Terminal 3 can run
`python dashboard.py` for the live dashboard.

Investigate a single previously generated case (no simulator invoked):

```powershell
python investigate.py --latest
python investigate.py --bundle "path/to/one/incident"
```

Use `--alert-id ID` for a specific signal in a bundle containing unrelated
alerts, `--max-calls 16` for the retrieval budget, and `--seconds 60` for the
investigation budget. The default report directory is `reports/`. Override
it with `--output PATH` outside the investigated bundle/session; reports
are newly created and never replace existing files.

### Optional AI planning

Offline mode is fully deterministic and uses **no LLM**. It is useful as a
reproducible baseline and for environments where model access is unavailable.
For genuine AI-driven planning, install an approved local Ollama instance,
download a local model separately, and start the local server. Use:

```powershell
python demo_level01.py --scenario schema --model YOUR_LOCAL_MODEL
```

The integration uses Ollama's local OpenAI-compatible chat completion API
at 127.0.0.1:11434, explicitly disables proxies and redirects, and only sends
allowlisted tool names and hypothesis status enums. The LLM selects which
read-only evidence tool to call next. Structural comparisons, evidence IDs,
confidence and classification remain deterministic, so model-generated
text cannot fabricate evidence or directly assert an RCA. Model temperature
is zero; seed is 42; token counts come from the provider when available.

Use the local model only in an approved environment. A missing or invalid
model response falls back to the deterministic planner and records the
failure in usage. **No local model is bundled, and actual model inference
must be validated on the demo machine.** The test suite mocks that transport.

### Output contract

Each report contains a decision, grouped related signals, severity
justification, first affected component, failure domain, confidence tier and
basis, supported/weakened/open hypotheses, causal chain with evidence IDs,
timeline, dependency paths and potential blast radius, missing evidence,
guardrail flags, review status, chronological tool/loop trace and usage.
The HTML page is an escaped, compact summary followed by expandable detail
and evidence links. The JSON ledger includes source-relative file names,
record numbers, SHA-256 hashes and sanitized structured values.

### Adapting external incident bundles

An input adapter is needed if an organizer's bundle uses a different format.
Normalize it into the documented filenames and shapes; do not include the
known root cause or simulator scenario. The native demo formats are visible
in the per-batch files described above. Files may be absent: the agent reports
missing evidence and avoids a confident answer.

For heterogeneous incidents, `observations.json` can contain independent
typed observations from provider metrics, configuration, history, logs or
code inspection. Example (the evidence format is illustrative, not a known
incident answer):

```json
[
  {
    "source_kind": "config",
    "domain": "infra",
    "component": "worker",
    "timestamp": "2026-01-01T09:00:00Z",
    "comparison": {
      "attribute": "configured_limit",
      "expected": 10,
      "actual": 2
    }
  },
  {
    "source_kind": "log",
    "component": "worker",
    "timestamp": "2026-01-01T09:01:00Z",
    "outcome": "failed"
  }
]
```

Use a common UTC ISO-8601 time format, truthful measured comparisons, source
categories and component IDs. The class label is a metadata hint, not a diagnosis.
A related component must appear in the dependency graph. A deviation and failure
on that component must be temporally ordered and have different source kinds.
Even then the generic diagnosis remains low confidence and explicitly requests
mechanistic evidence. Add typed observations from actual connectors, not fabricated
facts. `code_snapshot.json` and `past_incidents.json` accept lists of sanitized
structured records; no arbitrary repository access or execution occurs.

Nine class templates exist in `agent/playbooks.json`. Native comparisons
cover source delivery, schema incompatibility, counts, typed data quality and
benign revenue changes. SQL, GCP, access, infra, API and code templates use the
structured-observation adapter. They are not claims of production-ready support
for any unstructured vendor incident. To add a new class, add a unique template
with `mode: structured`, description, domain name and allowlisted evidence kinds.
An external read-only connector must normalize evidence accordingly. Add
regression cases that vary the names, symptoms and underlying conditions.
Additional native comparison methods may be registered in hypothesis evaluation.

### Guardrails and verification

- Evidence tools are fixed filename reads; no shell, remote Git mutation, source
  write, restart, permission change or arbitrary path tool.
- Evidence size, record count, tool-call count and investigation runtime are
  bounded. Source file symlinks and paths outside the bundle are rejected.
- Free-form messages, code bodies, SQL, tickets and sensitive keys are suppressed
  in review packages; CSVs are summarized instead of emitting customer rows.
  Heuristic redaction flags common token/email/phone patterns. This is a
  conservative prototype, not a certified PII/DLP solution; sanitize real
  bundles upstream and validate your organization's data policy.
- Prompt-injection-like content is flagged; no free-form retrieved text is sent
  to the optional model. Reports are escaped HTML. No confidence scores are
  presented as statistically calibrated probabilities.
- The future Level 02 remediation/approval decision workflow is intentionally
  not implemented. Level 01 stops at read-only diagnosis review.

Run the regression suite:

```powershell
python -m unittest discover -s tests -v
```

See [DESIGN.md](DESIGN.md) for the architecture, guardrails, usage and limits.
