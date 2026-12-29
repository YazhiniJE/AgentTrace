# AgentTrace

**SHAASTRA 2027 · IIT Madras–FedEx Self-Healing Platform Hackathon · Level 2**

**Team: IoTriple**

AgentTrace turns a data-platform alert into an evidence-backed diagnosis, a remediation recommendation, and a versioned package for human review. Level 1 scopes evidence and checks competing explanations. Level 2 proposes a fix or asks for more evidence, tests supported candidates in isolation, and records the engineer's decision. Approval never applies a change.

## Submission materials

| Requirement | Where to find it |
| --- | --- |
| Source code | [Level 1 investigation](agent/), [Level 2 remediation](remediation/), [approval workflow](approval/), and [dashboard entry point](dashboard.py) |
| Technical design | [Level 2 technical design (DOCX)](docs/LEVEL_2_TECHNICAL_DESIGN.docx) and [implementation guide](docs/LEVEL_2.md) |
| Approval packages and reasoning traces | [Submission samples](submission/README.md) with JSON approvals, printable reviews, and evidence-linked investigation and verification traces |
| AI usage declaration | [Submission usage declaration](submission/AI_USAGE.md) with per-stage measurements from the included runs |
| Evaluation | [Historical 42-case evaluation](docs/LEVEL_2_EVALUATION.md) and [Level 1 reliability audit](LEVEL1_FINAL_AUDIT.md) |

## How Level 2 evaluates fixes

**Remediation ranking.** This submission uses evidence gates, playbook options, Ollama, and bounded structural search. The verifier independently checks the evidence, target and candidate before a recommendation reaches approval.

**Counterfactual Remediation Twin (CRT).** The isolated validator runs the captured original and proposed replacement against the supplied acceptance examples. It supports read-only SQL on synthetic in-memory tables, a restricted Python expression evaluator, and bounded JSON configuration operations. It records pass or fail, compares results with the original behavior, and checks that previously passing examples remain passing. Schema recovery advice separately checks the available producer contract, field meaning, units and totals. The dashboard exposes validation results, risk, and rollback for engineer review. Production effectiveness remains unverified.

The separate [FixRank and CSV CRT prototype](https://github.com/YazhiniJE/AgentTrace/tree/4eab62254d07107b5168293464aff260189807cb/fixrank) trains a Random Forest on 18 illustrative incidents. It gates on evidence completeness and ranks known fixes using failure category, candidate type, and labeled outcomes. Its CSV validator tests field rename, empty-field insertion, and the original structure in a temporary copy, then checks field presence, values, and row preservation. The prototype scores are advisory. The submitted dashboard and the exports below use the Ollama and bounded-search workflow described above.

## Level 2 quick start

From the repository root, use Python 3.12 and Ollama. On Linux or macOS, run `./setup.sh` to prepare the virtual environment, start Ollama if needed, pull `qwen2.5:7b`, and launch the dashboard. `./setup.sh --check` runs the automated checks.

On Windows, start the Ollama app or run `ollama serve` in a separate terminal. Then run these commands in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-ai.txt
ollama pull qwen2.5:7b
.\.venv\Scripts\python.exe dashboard.py
```

Open the [local dashboard](http://127.0.0.1:8088/).

1. Select Case 16 and click Run. Check the filter row count in Causes and the proposed SQL change in Remediation. Expand Compare test outputs to inspect the isolated checks.
2. Open Approval. Review the risk and rollback plan, then record a decision. Approval records the review only. Request investigation to create a new revision.
3. For a live alert, create the `runtime` directory and start `python investigate.py --watch --agent langgraph --model qwen2.5:7b` with the virtual environment active. In another terminal run `python main.py demo --scenario schema`. Select **Live monitor**, wait for the diagnosis, then click **Prepare approval**.
4. Generate all 16 practice packages with `python level2.py --all --model qwen2.5:7b --output reports/submission` in the virtual environment. Each contains JSON, HTML, trace, and usage files. The evaluation page shows local runs. See the [historical 42-case evaluation](docs/LEVEL_2_EVALUATION.md) for original results across development builds.

## Run a demo

Use **Python 3.12** with SQLite support. Download and extract the repository or clone it with the following commands:

```sh
git clone --branch fix/windows-live-monitor https://github.com/YazhiniJE/AgentTrace.git
cd AgentTrace
```

Open a terminal in the folder containing `demo_level01.py`. The offline path uses the standard library and needs no account, API key, cloud project or model download.

```sh
python --version
python demo_level01.py --scenario schema
```

If your system uses `python3` or `py -3.12`, substitute that command for `python`. The simulator runs a healthy batch and then renames the required `unit_price` column. The alert says the sales report is stale. To find out why, the investigator compares the delivered columns with the contract and checks the failed transformation and skipped warehouse step.

Expected offline output, abbreviated:

```text
real_incident | high | high
Investigation mode: deterministic
Delivered data lacks required schema fields: unit_price
```

The first line gives the decision, severity and confidence. Open the printed `review.html` path. Follow an evidence ID to inspect the record supporting the claim. Compare with these controls:

| Command | What to check |
|---|---|
| `python demo_level01.py --scenario normal` | Healthy batch with no signal |
| `python demo_level01.py --scenario missing` | Successful execution with only 2 of 10 expected records |
| `python demo_level01.py --scenario demand_dip` | Lower sales confirmed by the source, classified as a technical false alarm |
| `python demo_level01.py --domain banking --scenario permission_denied` | Upstream permission deviation and a failed step, with limited causal evidence |

## Dashboard

**Recommended judging walkthrough:** install the model and AI dependencies below, launch `python showcase.py --serve`, open the local dashboard, select Case 01 and click **Run**. Follow Summary, Causes, Evidence and Activity; download the diagnosis JSON, trace and usage. Case 02 demonstrates a distinct schema/type-contract failure. Cases 10, 11, 12, 13 and 14 cover incomplete evidence, contradiction, healthy operation, false alarm and concurrent faults. A numbered-case Run executes real local inference where an alert exists; the offline practice ZIP is deterministic and must not be presented as an LLM run.

1. In terminal 1 run `python showcase.py --serve`. Leave it running.
2. Open [Live monitor](http://127.0.0.1:8088/?case=live) or select **Live monitor** under **Test case**.
3. In terminal 2 run `python demo_level01.py --scenario normal`. Wait for **All clear**.
4. Run `python demo_level01.py --scenario schema`. Expect **Problem detected**. Keep the tab visible and close expanded details to allow the next 10-second refresh.
5. Inspect **Summary**, **Causes**, **Evidence** and **Activity**. Expand **Usage and downloads** in Summary for JSON exports. Stop the server with Ctrl+C.

The live monitor reads the latest local batch and its matching published investigation. The local JSON endpoint is [GET /api/latest](http://127.0.0.1:8088/api/latest). The **Run** button on a numbered case uses local Ollama with the optional AI dependencies. For offline access to all 14 practice reviews, run `python showcase.py`, extract the printed `practice.zip` and open `index.html`.

### Continuous monitoring

Start `python investigate.py --watch` in one terminal, then run the following in another:

```sh
python main.py live --scenario schema --interval 15 --cycles 3
```

The simulator produces a baseline, failure and recovery. The watcher polls completed alert bundles every two seconds. It can process earlier sessions on startup. Its retry and deduplication state lasts for the process lifetime. Inspect the batch ID before comparing reports. Use `python investigate.py --latest` for a single pass.

## Model setup

The default deterministic workflow selects evidence using playbooks and reassesses hypotheses after each read. Use `--agent langgraph` for model-generated hypotheses and verification. Install the pinned [AI dependencies](requirements-ai.txt) in a virtual environment. Activate it in each terminal running AI commands.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-ai.txt
```

**Linux or macOS**

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-ai.txt
```

### Local Ollama

Install [Ollama](https://ollama.com/download). Start the app or run `ollama serve` if the server is stopped. In a second terminal:

```sh
ollama pull qwen2.5:7b
ollama list
python demo_level01.py --scenario schema --agent langgraph --provider local --model qwen2.5:7b
```

Restart the dashboard in the activated environment for numbered cases. The local model keeps evidence on the machine and avoids hosted API charges. Latency and memory use depend on hardware and context size. Use a downloaded local tag. The client requires JSON Schema support on `127.0.0.1:11434/v1/chat/completions` and active context information from `/api/ps`. For context errors increase the active context window and check `ollama ps`. Extending a timeout alone cannot increase that window.

### Optional OpenAI API

Use only approved, sanitized evidence. This path sends evidence to an external service and can incur API charges. Set `OPENAI_API_KEY` through your secret manager or a session-only environment variable. Never put credentials in source, input files or shell history. Choose a compatible model available to your account.

```sh
python demo_level01.py --scenario schema --agent langgraph --provider openai --model gpt-4o --allow-external-model
```

CLI defaults are 180 seconds per model request and 600 seconds total for LangGraph, or 60 seconds total for the baseline. Set `--request-timeout` and `--seconds` between 1 and 900. The dashboard uses a separate 120-second graph budget. CLI fallback requires `--allow-fallback`. Check `usage.mode`, provider and model calls before reporting an AI result.

## Investigation workflow

| Stage | Implementation |
|---|---|
| Observe and detect | [Simulator](simulator/) and [pipeline](pipelines/) generate operational records. [Monitoring](monitoring/signals.py) compares freshness, rows and revenue with the contract and prior run. |
| Scope | [Evidence reader](agent/evidence.py) validates and projects records. [Workflow](agent/workflow.py) groups related alerts by identity, time and dependency path. |
| Investigate | [Investigator](agent/llm_graph.py) retrieves logs and metrics, then handles follow-up requests. The Diagnostician proposes competing hypotheses, including typed evidence comparisons when available. The Verifier evaluates the alternatives and can trigger another round. |
| Diagnose | [Grounding checks](agent/grounding.py) test supported assertions against cited records. [Conflict checks](agent/conflicts.py) preserve disagreements and competing causes. The independent detector supplies the incident decision. |
| Review | [Report writer](agent/report.py) saves JSON, HTML, trace and usage outside the input bundle. |

The graph allows two rounds and up to four model calls. Its [12 read-only tools](agent/llm_tools.py) cover logs, metrics, changes, dependencies, configuration, deployments, schemas, data quality, API history, service health, execution history and diagnostics. Evidence comes from scoped records. Simulator scenario names and evaluation answers stay outside the investigator input.

## Inputs

| Input | How to run |
|---|---|
| Built-in scenarios | `python main.py list-scenarios` |
| Existing evidence directory | `python investigate.py --bundle PATH` with optional `--alert-id ID` |
| [News and sports snapshots](examples/telemetry.jsonl) in PowerShell | `Get-Content examples/telemetry.jsonl \| python investigate.py --stream` |
| Same snapshots in Bash | `python investigate.py --stream < examples/telemetry.jsonl` |
| [Conflicting observations](examples/conflict.jsonl) | Substitute `examples/conflict.jsonl` in either stream command |

### Evidence bundles

Use one directory per execution. Only `alerts.json` is required. Missing evidence can prevent diagnosis. A valid empty array means no signal. An example alert is shown below.

```json
[{"alert_id":"a17","batch_id":"b42","component":"view","metric":"rows","observed":0,"expected":10000,"timestamp":"2026-12-01T10:05:00Z"}]
```

| Files | Contents |
|---|---|
| `platform.json`, `run.json` | Components, upstream/downstream edges, expected schema, SLA, execution status and ordered steps |
| `logs.jsonl`, `metrics.json` | One event per line and a batch measurement object |
| `source.csv`, `source_manifest.json`, `report.json` | Delivered rows, producer totals and published output |
| `observations.json`, `changes.json` | Typed comparisons and timestamped changes |
| `code_snapshot.json`, `past_incidents.json` | Sanitized code metadata and prior execution records |

Use technical IDs, matching execution keys and ISO timestamps. Naive times assume UTC. The first alert anchors a 15-minute correlation window unless selected explicitly. Identical alerts collapse. Conflicting copies of an ID invalidate the input. Use regular, unlinked files up to 1,000,000 bytes and at most 250 alerts. Publish `alerts.json` last by atomic replacement. The watcher waits for it and retries a failed version three times. Replace the alert file after correcting the bundle or replay it with `--bundle`.

### Verifying the published result

A revenue-drop alert can be cleared only when the published batch, delivered CSV, manifest and metrics reconcile. The reader independently totals completed orders using whole-unit prices. For a whole-unit ledger with an `amount` column, set `data_contract.aggregation` to `sum_amount` in `platform.json`. Other aggregation rules require an adapter. Missing or contradictory proof leaves the alert unresolved. A truncated evidence read also prevents high confidence.

For a reproducible check, run `python -m unittest discover -s tests -p test_audit_regressions.py`. The tests use temporary synthetic batches and include empty reports, unrelated steps, two independent failures and a late alert.

### Shared telemetry stream

Each JSON line describes one monitoring window with `batch_id`, `timestamp`, component `steps` and a numeric `signal`. Rules are `max`, `min` or `equals`. Include actual evidence from the same window. Use the [stream contract](docs/STREAM.md) to map other platforms without registering an industry. A new measurement may require updates to [normalization](agent/telemetry.py), [comparisons](agent/measurements.py) and [playbooks](agent/playbooks.json). Keep ground truth separate and test unseen names, healthy inputs and conflicting records.

Use acyclic step dependencies and nonnegative integer record counts. Supply optional `criticality` on a step for impact assessment. The stream skips duplicate snapshots within the last 1,024 processed alerts in the current process. Updated evidence creates a new snapshot. Unknown paired sensor readings are omitted with an `unsupported_observation` flag. Invalid identities and future timestamps still reject the snapshot.

### Representative failures

The [scenario guide](docs/MEMBER_2.md) covers 27 probes in addition to the original CSV scenarios. Run a probe with `python demo_level01.py --scenario NAME`.

| Failure class | Example | Evidence to inspect |
|---|---|---|
| Data pipeline | `job_timeout` | Scheduler duration and failed stages |
| Schema | `schema` | Expected and delivered fields, change history |
| SQL | `incorrect_join` | SQLite join cardinality |
| Cloud service | `bigquery_outage` | Provider status and job failure |
| Access and connectivity | `permission_denied` | Permission change and execution log |
| Infrastructure | `disk_full` | Free storage and failure event |
| API or dependency | `api_rate_limit` | Gateway status and affected dependencies |
| Data quality | `duplicate` | Duplicate keys and contract violations |
| Application code | `python_exception` | Exception and projected stack frames |

Some probes execute SQLite or Python locally. Provider, network and infrastructure readings are simulated. For an isolated replay run `python demo_replay.py --pool 0`. It tests combinations of gateway, release and pool settings against a two-row publication model. Only restoring both pool and gateway recovers this example. Results apply to that model alone.

## Outputs

Each investigation writes a new `reports/diagnosis-*/` directory. Open `review.html` for human review. Use `diagnosis.json` for the full machine-readable report, `trace.json` for observable investigation activity and `usage.json` for execution measurements.

| Level 1 output | JSON location in schema version 1 |
|---|---|
| Incident identity and summary | `incident.signals[].alert_id`, available batch IDs, `diagnosis.what_went_wrong` |
| Initial abnormal signal | `incident.signals[]` |
| Classification and severity | `decision`, `diagnosis.domain`, `severity`, `severity_justification` |
| Affected components | `incident.affected_component`, `diagnosis.first_affected_component`, `observed_impact` |
| Investigation activities | `trace[]` |
| Evidence and references | `evidence[]`, source record numbers, hashes and matching `evidence_ids` |
| Timeline | `timeline[]` |
| Evaluated hypotheses | `hypotheses[]`, `diagnosis.unresolved_hypotheses` |
| Dependencies | `dependencies.upstream_of_signal`, `dependencies.potential_downstream_of_first_component` |
| Root cause and propagation | `diagnosis.primary_root_cause`, `diagnosis.causal_chain`, `diagnosis.cascading_failures` |
| Confidence | `diagnosis.confidence`, `diagnosis.confidence_basis`, optional `diagnosis.confidence_score` |
| Gaps and limitations | `diagnosis.missing_evidence`, `conflicts`, `coverage` |

Decisions are `real_incident`, `technical_false_alarm`, `insufficient_evidence` or `no_signal`. A real incident may have a null primary cause. The baseline uses qualitative evidence strength. LangGraph checks individual claims and supporting records; for typed ballots a unique supported vote nominates a cause. A verified primary requires a supported explanation and a score of at least 70. High confidence starts at 85. Conflicts and classification disagreement cap the score at 60. These are evidence checks, not probabilities.

For a usage declaration, retain the exact revision, model tag and build, provider, external services, wall time, tool and model calls, token counts and available per-call timings. Keep unknown values distinct from zero. Measure CPU and peak memory separately on the demonstration machine. The practice ZIP contains deterministic results and a usage manifest.

## Tests

```sh
python verify.py
python -m unittest benchmarks.test_benchmark benchmarks.stage3.test_stage3 benchmarks.stage4.test_stage4 benchmarks.stage5.test_stage5
```

Install the optional AI dependencies to include graph and SQL validation tests. The Windows submission code passed 145 project tests and 21 benchmark tests. Automated model tests use scripted responses or mock transport. The [submission samples](submission/README.md) record actual Ollama inference. See the [benchmark protocol](benchmarks/README.md) and [verifier evaluation](MEMBER1_REPAIR.md) for the evaluation methods.

For a real local-model evaluation (Ollama running), use `python -m benchmarks.verification_live reports/live-review`. The development cases and historical benchmarks are not a measure of accuracy on hidden or production incidents.

## Limitations

- Restrict input access to read-only, immutable, sanitized files. Keep reports in a separate writable directory. Input projection and redaction cannot detect every secret hidden in technical identifiers. Treat embedded instructions as untrusted.
- The local dashboard displays the latest monitored batch. Stream investigations print independent report paths. A live platform needs a read-only exporter and must emit checks even when a feed goes silent.
- Unknown telemetry can require an adapter. A sequence of events alone cannot establish causality. Potential downstream impact does not measure actual business loss.
- The [recorded local model evaluation](MEMBER1_REPAIR.md) found a contract mismatch where the model did not establish a verified cause. The offline schema example cannot establish model accuracy.
- Level 1 stops at diagnosis and human review. The agent has no remediation, deployment or repository write tools.

See the [submission technical design](docs/Technical%20Design%20Document.docx), [engineering design](DESIGN.md) and [demonstration guide](docs/MEMBER_4.md) for architecture, sample packaging and evaluation procedures.
