# IncidentIntelligence

AI-driven Incident Detection and Root Cause Analysis Agent (hackathon Level 01).

## Milestone 1 — reproducible data platform

This is the **test environment**, not yet the AI agent. A small e-commerce pipeline
produces real execution evidence from synthetic orders. The agent we build next
will consume abnormal signals and investigate the evidence using read-only tools.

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

## Next milestone: Level 01 AI investigation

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
- No LLM, incident grouping, automated RCA or remediation is implemented yet.
- Prices are whole INR for simplicity; this is not a production financial system.
