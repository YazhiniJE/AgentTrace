# IncidentIntelligence

## Level 01 demo and verification

Use Python 3.12 from the repository root. The demo uses the standard library.
Run `python showcase.py --serve` and open [the local monitor](http://127.0.0.1:8088).
Use the **Test case** dropdown to switch between all 14 demos and the live
monitor. Select a numbered case and click **Run**. Use **Summary**, **Causes**, **Evidence** and **Activity** to review the case on one page. Downloads are in **Summary**.
The Run button uses
the installed `qwen2.5:7b` model and requires Ollama to be running plus the
optional AI dependencies.
Extract the printed practice ZIP and open `index.html` to browse all 14 reviews.

Run `python verify.py` for the test suite. Install `requirements-ai.txt` in a
virtual environment to include the optional model integration tests.
See [Member 4's demo and submission guide](docs/MEMBER_4.md) for the test
matrix, model run, review handoff and reproduction commands.

For live platforms use [one shared monitoring stream](docs/STREAM.md). The named domains below are optional simulator fixtures. Replay two different platforms together with `python investigate.py --stream < examples/telemetry.jsonl`.


AI-driven Incident Detection and Root Cause Analysis Agent (hackathon Level 01).

## Multi-domain evidence demo

Run from the repository root with Python 3.10 or newer.

```bash
python main.py list-scenarios
python demo_level01.py --domain banking --scenario permission_denied
python main.py live --domain healthcare --scenario column_renamed --cycles 3 --interval 1
```

See [the Member 2 guide and test report](docs/MEMBER_2.md) for the 27 new
offline scenarios, evidence format, read-only tools and evaluation limits.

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

Open http://127.0.0.1:8088 in a browser. The dashboard refreshes every ten seconds.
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
python verify.py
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
in the per-batch files described above. The alert file is required. Other evidence may be absent and can reduce coverage.

#### Phase 1 input and isolation contract

Supply `alerts.json` as an array of up to 250 objects, each with a nonempty
technical `alert_id` and `component`. Only a valid empty array means no signal.
Missing, malformed, oversized, ambiguous or unsafe alert inputs raise a validation
error. Identical records collapse. Reusing an ID with different content invalidates
the batch. The watcher polls every two seconds and reports three failed attempts
per run directory before skipping it for this process. After correction, replay
with `python investigate.py --bundle PATH`.

Use `--alert-id X` to choose the anchor. Without it, the first alert is used.
Provide matching `batch_id`, `run_id`, `execution_id`, `incident_id` and ISO
`timestamp` wherever available. Grouping requires matching identifier values and
presence, matching timestamp presence, a 15-minute window around the anchor,
and the same component or a directed upstream/downstream relationship.
Naive times are treated as UTC. Split long or independent executions into separate
bundles. The watcher processes the default group unless an ID is supplied.

Use technical identifiers of 1-120 ASCII letters, digits, underscores, dots,
hyphens or colons, starting with a letter, digit or underscore. Never encode
personal data or credentials in IDs, schema names, labels or measurements.
The reader projects known fields per source, removes unknown nested fields,
keeps typed observations and CSV summaries, and drops raw message bodies.
Some sensitive-looking identifiers are rejected. Use anonymous technical aliases.
Only use approved synthetic or upstream-sanitized inputs. This filter cannot
identify every secret disguised as an allowed value. Dashboard responses expose
sanitized batch state, while investigation packages are scoped to one alert group.
Files including the latest pointer must be regular, single-link files up to
1,000,000 bytes. Linked directories and traversal pointers are unsupported.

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
python verify.py
```

See [DESIGN.md](DESIGN.md) for the architecture, guardrails, usage and limits.

---

## Milestone 3 — Full three-node LangGraph AI workflow

This is the new Level 01 AI path. The original deterministic investigator
remains available as a baseline; `--agent langgraph` enables LLM-generated
hypotheses and LLM verification instead of merely choosing among predefined
hypothesis statuses. **No Level 02 remediation or approval actions are added.**

### Install and run (Windows / VS Code)

From the repo root, with Python 3.12 recommended:

```powershell
python -m pip install -r requirements-ai.txt
```

There are only two direct dependencies, LangGraph and LangChain OpenAI.
ChromaDB is not needed: the tools query the current incident bundle
directly. All evidence remains read-only.

**Option 1: approved OpenAI API (requires an API key and API billing credits).**
Only use an externally hosted model if the organizer/environment approves the
provider and the evidence is approved to leave the environment. For our
synthetic simulator, explicitly opt in. Enter the key locally and do not
share it, commit it, or paste it into the chat.

```powershell
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "OpenAI API key" -AsSecureString)).Password
python demo_level01.py --scenario schema --agent langgraph --provider openai --model gpt-4o --allow-external-model
```

API model availability depends on your API account; replace the model name
with a compatible chat-completion model if needed. API billing is separate
from a ChatGPT subscription. See the [OpenAI API quickstart](https://developers.openai.com/api/docs/quickstart).

**Option 2: local model**, recommended for sensitive evidence. Install an
approved local Ollama server, download an appropriate local model and start
the server; `ollama list` shows the installed names. Use a model that responds
reliably to JSON requests. Do not choose a cloud-backed Ollama tag.

```powershell
python demo_level01.py --scenario schema --agent langgraph --provider local --model YOUR_INSTALLED_MODEL
```

Local LangGraph inference uses loopback `127.0.0.1:11434` with proxies and
redirects disabled. Ollama must support JSON Schema on `/v1/chat/completions`
and report the loaded model's context length through `/api/ps`.

Both CLIs accept `--request-timeout 180` per LangGraph call and `--seconds 600`
for the whole graph (defaults shown, range 1 to 900 seconds each). Each request
is limited to the remaining investigation time. The graph still allows at
most four model calls. The baseline retains its 60-second default.

Check `usage.inference` in `diagnosis.json` for per-call times, JSON validation,
token usage and local context size. The graph rejects oversized evidence
instead of skipping records. After local inference it rejects responses with
missing context data or token usage reaching the active window. Increase
Ollama's context for context errors. Increasing the timeout only helps slow
requests. The offline tests simulate inference.
The automated tests use scripted responses and a local mock HTTP server.
A separate [local Qwen smoke test](docs/MEMBER_4.md) exercised real inference.

To investigate an alert from the dashboard:

```powershell
python investigate.py --latest --agent langgraph --provider openai --model gpt-4o --allow-external-model
```

To continuously investigate completed alert batches, use `--watch` instead of
`--latest`. Use `--bundle PATH` for external normalized bundles. The
`--allow-fallback` flag permits a clearly labelled deterministic fallback
after a model request/JSON failure; otherwise a failed model call exits with
a sanitized error. The default mode remains the offline deterministic baseline.

### Exactly three graph nodes

```text
START
  |
Investigator: read alert, initial logs, metrics, manifest and schema
  |
Diagnostician (LLM): generate 2–4 testable hypotheses and request tools
  |
Verifier (LLM): fetch requested evidence, test competing hypotheses,
                cite actual evidence; application scores coverage
  |                                 |
  | score >= 70 or retry used       | score < 70 and budget remains
  v                                 |
 END  <-----------------------------+ (one loop through Investigator)
```

The model generates novel hypothesis statements dynamically from safe
structured evidence; it is not supplied with the simulator's selected
scenario or the deterministic RCA. The detector's objective classification
is retained and must agree with the model's classification before a
high-confidence diagnosis can be shown. The model-selectable tools are
implemented in `agent/llm_tools.py`:

| Tool | Read-only evidence |
|---|---|
| query_logs(service, time_range) | Current batch execution logs and run history |
| get_recent_changes() | Recorded change events, code snapshot metadata, past incidents |
| get_metrics(service) | Metrics, manifest, source schema/quality summary, report, typed observations |

The current local adapter only supports the incident batch (time_range=batch);
batch aggregates require wildcard service. See [additional views](docs/MEMBER_2.md). Requests are validated against the allowed tool
names, known component IDs and bounded retrieval count. No arbitrary path,
shell command, write, URL or operation can be expressed. Tool choices and returned
evidence IDs are recorded in the chronological trace. This is a simple
structured-JSON tool dispatch protocol rather than a native provider-specific
function-calling loop.

### Output and confidence

The same JSON and HTML review outputs now include an evidence confidence
score, the model-generated hypotheses and statuses, cited causal chain,
actual model and token usage, graph rounds, prompts' hash and tool-call count.
A reference must be an ID actually exposed in the verifier prompt. Root-cause
claims without valid citations, valid component, competing-hypothesis review,
or multiple corroborating evidence source files receive reduced confidence.
Confidence is an evidence-coverage heuristic, **not a calibrated probability**.
It does not prove that the LLM's claims are semantically entailed by citations.
The verifier assesses support and the runtime checks citation identities.
Below 70, a single additional investigation loop is allowed; afterwards,
an uncertain result explicitly lists missing evidence rather than presenting
a guessed root cause as fact. Maximum four model requests.

Raw customer rows and free-form log/commit/code bodies remain suppressed;
the model sees sanitized structured evidence and the evidence's record
identities. Context is size-bounded and external tracing is disabled.
Existing heuristic redaction is not certified data-loss prevention; approve
and sanitize incident bundles upstream. This project continues to use
synthetic incidents and normalized evidence adapters, not live enterprise
connectors. No actual Git commit is fabricated: a synthetic source-contract
change has a recorded change event, not an invented commit hash.

### Run all regression tests

```powershell
python verify.py
```

With the AI requirements installed the suite includes graph execution,
model-selected reads, one low-confidence retry, citation rejection, redaction,
external authorization, fallback, healthy false alarm and actual LangChain
HTTP serialization through a mocked transport. Without the optional
dependencies, AI-only tests are skipped; the baseline still works.

## Counterfactual replay and conflicting evidence

Run these commands from the repository root. They use local synthetic data.

```bash
python demo_replay.py
python demo_replay.py --pool 0
python demo_replay.py --release 3 --gateway 200
python investigate.py --stream < examples/conflict.jsonl
```

For the last command in PowerShell use `Get-Content examples/conflict.jsonl | python investigate.py --stream`.

The first three commands investigate a synthetic feed publication and then run a separate offline experiment. The experiment reconstructs settings from the projected evidence, verifies the observed and healthy controls, then resets every subset of changed settings against the same two input rows. Each trial starts fresh. The gateway, release compatibility and connection pool are simulated. Publication uses in-memory SQLite. Defaults model a benign release and pool change plus a rejected request. Setting pool to zero introduces a second blocker. Release 3 models incompatibility. The report lists every trial and the sets of resets for which no smaller subset restored output. Replay is specific to this workload. It cannot prove production causality or change a live system. The agent has no intervention tool.

The last command demonstrates a successful scheduler run with stale output and zero of 10,000 required rows. Stream snapshots may supply metrics, manifest and sla objects using the existing evidence fields. Only declare record_count_must_match_source_manifest when the transformation preserves row count. The check does not assume aggregations preserve input count.

Investigation checks scoped evidence for contradictory delivery records, step/log disagreements, simultaneous measurement discrepancies, output inconsistencies and competing supported explanations. JSON conflicts and HTML reviews show evidence links and follow-up checks. The investigator withholds a unique cause and lowers confidence when a conflict remains. Logs may describe a successful retry, so a disagreement requires review. The check operates on available records within one investigation. It does not assign trust scores to providers or reconcile attempts across windows.
