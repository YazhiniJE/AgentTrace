# AgentTrace — Current implementation status

**Level 1 baseline for Level 2 development**

| Project information | Current value |
| --- | --- |
| Repository | [YazhiniJE/AgentTrace](https://github.com/YazhiniJE/AgentTrace) |
| Branch | [`fresh-main`](https://github.com/YazhiniJE/AgentTrace/tree/fresh-main) |
| Baseline commit | [`566c3a2`](https://github.com/YazhiniJE/AgentTrace/commit/566c3a22e63cb3beaa298d088694ec35c9802c1c) — Add Level 1 technical design and submission README |
| Status checked | 28 December 2026 |
| Current scope | Level 1 — Incident Detection and Root Cause Diagnosis |
| Dashboard | [http://127.0.0.1:8088](http://127.0.0.1:8088/) |
| Regression tests | 116/116 project tests and 20/20 offline benchmark tests passed |

## 1. Executive summary

AgentTrace accepts abnormal signals from a data platform, gathers evidence, evaluates competing explanations, and generates an evidence-backed diagnosis for an engineer. It supports a deterministic offline investigation and a local LLM-powered LangGraph investigation using Ollama.

The current baseline includes a synthetic data platform, normalized incident ingestion, all nine hackathon failure domains, read-only investigation tools, a grounding and conflict verifier, dependency analysis, a local dashboard, and downloadable diagnosis reports.

The dashboard and Ollama service were running at the time of this review. A real inference run completed successfully. The automated regression suite and offline benchmark suite both passed. The available practice inputs are synthetic, and verified diagnosis performance on unseen real-world incidents is still unknown.

## 2. Technology stack

| Layer | Technology | Usage |
| --- | --- | --- |
| Runtime/backend | Python 3.12.13 (tested) | Core investigation, CLI, simulation, dashboard server and reports |
| Agent orchestration | LangGraph 1.3.5 | Investigator, Diagnostician and Verifier nodes and conditional investigation loops |
| LLM integration | langchain-openai 1.8.11 | Structured model requests, local inference and optional hosted inference |
| Local model | Ollama 0.40.21, `qwen2.5:7b` (local model ID `845dbda0ea48`) | Model-generated hypotheses, competing explanations and verification judgments |
| Supporting packages | Pydantic 2.14.4, OpenAI SDK 3.76.1, HTTPX 0.29.0 (installed versions) | AI stack data validation, client and transport dependencies |
| Offline baseline | Python standard library, JSON, JSONL, CSV | Deterministic detection, investigation, evidence and reports |
| Data platform | SQLite and Python | Simulated warehouse and selected realistic failure and replay scenarios |
| Dashboard | HTML, CSS, vanilla JavaScript and Python `ThreadingHTTPServer` | Local monitor, case selection, streaming investigation and review |
| Evidence integrity | SHA-256 and application-generated evidence IDs | Provenance references and report/input matching |
| Testing | Python `unittest` | Unit, integration, security, model-contract and benchmark regression checks |

The offline path requires the Python standard library. Install the optional AI packages with `requirements-ai.txt`. The project currently uses local files for incident evidence and reports, and SQLite for simulator workloads. Model selection and provider are configurable on the CLI, while the dashboard selects `qwen2.5:7b` locally. The OpenAI API option requires explicit opt-in and appropriate credentials.

## 3. System architecture

```mermaid
flowchart TD
    A[Platform simulator or authorized evidence bundle] --> B[Alert ingestion and normalization]
    C[JSONL telemetry stream] --> B
    B --> D[EvidenceStore: scope, redact, validate and identify]
    D --> E[Deterministic detection and alert correlation]
    E --> F{Investigation mode}
    F -->|Offline| G[Playbook-based investigation]
    F -->|LangGraph| H[Investigator]
    H --> I[Diagnostician]
    I --> J[Verifier]
    J -->|More evidence useful and budget available| H
    G --> K[Diagnosis and evidence package]
    J -->|Verified or unresolved| K
    K --> L[JSON, trace, usage and HTML review]
    L --> M[Dashboard and engineer review]
```

### 3.1 Platform and ingestion

- `main.py`, `pipelines/` and `simulator/` create synthetic processing runs, including ingestion, transformation, SQLite warehouse loading and reporting.
- `monitoring/signals.py` detects abnormal freshness, record counts, revenue and related conditions.
- `investigate.py` accepts a normalized evidence directory, the latest completed batch, a continuous watch mode or a JSONL telemetry stream.
- `agent/stream.py` and `agent/telemetry.py` normalize heterogeneous telemetry into the shared evidence contract.
- Input bundles can contain `alerts.json`, `platform.json`, `run.json`, `logs.jsonl`, `metrics.json`, `source.csv`, `source_manifest.json`, `report.json`, `observations.json`, `changes.json`, `code_snapshot.json` and `past_incidents.json`.

### 3.2 Evidence and detection

`agent/evidence.py` implements the bounded evidence reader. It creates stable evidence IDs, source filenames, record indices and SHA-256 hashes. It filters supported record fields, sanitizes sensitive values and flags suspected instruction-like text. The reader enforces file-size limits of 1 MB and record-count limits of 250 per file, rejects symlinks and confines reads to allowed files in the incident directory.

`agent/workflow.py` correlates signals by execution identity, time and dependency paths. The independent detector determines the incident decision and severity using observed failures, data contracts and available source/output evidence.

The four public decision states are `real_incident`, `technical_false_alarm`, `insufficient_evidence` and `no_signal`. A real incident can have an unresolved root cause.

### 3.3 Agentic investigation

The LangGraph implementation lives in `agent/llm_graph.py`.

| Node | Responsibility |
| --- | --- |
| Investigator | Retrieve scoped evidence and perform permitted follow-up queries. |
| Diagnostician | Generate competing hypotheses from retrieved evidence, including typed comparisons where available. |
| Verifier | Evaluate hypotheses and their citations, check proposed conclusions and request further evidence when useful. |

The workflow allows up to two rounds and four model calls. It defaults to a 600-second overall CLI budget and a 180-second model-request timeout. The dashboard uses a 120-second graph budget. Default evidence call budget is 16, with a maximum of six model-directed tool dispatches. Model settings include temperature 0 and seed 42.

The deterministic route uses `agent/playbooks.json`, `agent/planner.py`, `agent/workflow.py` and structured measurements. The live graph also retains independent incident triage, while model hypotheses and verifier results drive publication of its root-cause diagnosis.

### 3.4 Read-only investigation tools

`agent/llm_tools.py` exposes 12 scoped tools.

| Tool | Evidence retrieved |
| --- | --- |
| `query_logs` | Logs and execution steps |
| `get_recent_changes` | Changes, code metadata and history |
| `get_metrics` | Metrics, source summaries, manifests, reports and observations |
| `get_dependencies` | Component dependency graph |
| `get_config` | Configuration and relevant changes |
| `get_deployments` | Deployment and change metadata |
| `get_schema` | Data contracts and schema observations |
| `get_data_quality` | Source and manifest quality evidence |
| `get_api_history` | Gateway observations |
| `get_service_health` | Provider, host, network and scheduler observations |
| `get_execution_history` | Runs and historical records |
| `get_diagnostics` | Logs, code metadata and runtime observations |

Tools validate names, components, time ranges and arguments before returning permitted records. These tools operate on normalized evidence files supplied to the investigator. Live enterprise connectors would require authorized adapters and access.

### 3.5 Grounding, confidence and safety

- `agent/grounding.py`, `agent/comparisons.py` and `agent/measurements.py` check typed assertions, measured/expected values, temporal ordering, component associations and causal claims.
- `agent/conflicts.py` checks conflicting records and competing causes.
- The graph verifies that cited evidence was made visible to the model and checks selected hypotheses against supporting and contradictory evidence.
- A verified primary diagnosis requires a supported selection and score of at least 70. Scores of at least 85 produce high confidence, scores of 70–84 medium confidence, and lower scores low confidence. The score represents heuristic evidence coverage and requires careful interpretation.
- Unresolved cases retain hypotheses, conflicts and missing-evidence details.
- The investigation has read-only tool permissions. Model-accessible arguments cannot express arbitrary shell commands, network URLs or file paths. External inference requires explicit opt-in, and dashboard fallback is disabled.

### 3.6 Reporting and dashboard

`agent/report.py` writes the diagnosis, investigation trace, usage and human-readable report outside the incident input directory. `agent/monitor.py` publishes an atomic report reference associated with the input snapshot and content digests.

The current dashboard (`dashboard.py`, `dashboard.html`, `dashboard.css`, `dashboard.js`) has a selector with 14 demo cases and a Live Monitor. Selecting a numbered case provides a Run action. During inference the server streams structured newline-delimited JSON progress and the interface displays the investigation phases and available evidence.

| View | Contents |
| --- | --- |
| Summary | Incident status, severity, confidence, first affected component and expandable review details |
| Causes | Competing explanations, checks and supporting evidence links |
| Evidence | Plain-language observations and expandable source details |
| Activity | Timed progress, timeline and investigation trace |
| Usage and downloads | Model, calls, tokens and exportable JSON |
| Live Monitor | Latest batch and matching published diagnosis, refreshed periodically |

The Level 1 review state is `awaiting_engineer_review`. The dashboard presents suggested checks. A persistent approve/reject/request-investigation workflow and remediation recommendations are Level 2 development work.

## 4. Supported incident domains

| Domain | Example synthetic evidence |
| --- | --- |
| Data pipeline failure | Completed prerequisites 3 of 4 |
| Schema/data-contract change | Two type conflicts in a catalog |
| SQL/transformation error | Join returns 951 records instead of 317 |
| GCP/service issue | Remote region latency 1740 ms instead of 85 ms |
| Authentication/connectivity | Invalid archive session |
| Infrastructure/configuration | Three memory kills |
| API/dependency issue | HTTP 503 instead of 204 |
| Data quality | 19 out-of-range values |
| Application/framework defect | Incompatible library major version |

The system also handles healthy operation, reconciled business changes, insufficient evidence, contradictions and concurrent failure candidates. The fixture measurements represent controlled synthetic inputs and do not establish coverage of every real failure mechanism in these classes.

## 5. Current verification results

### 5.1 Automated tests — rerun on 28 December 2026

| Suite | Tests | Result | Duration |
| --- | ---: | --- | ---: |
| Project regression (`verify.py`) | 116 | 116 passed | 5.292 s |
| Offline benchmark stages | 20 | 20 passed | 0.020 s |
| Combined | 136 | 136 passed | — |

Project test coverage includes simulator workloads, normalized streams, detection, evidence access boundaries, input tampering, injection/redaction, graph behavior, citation validation, service corroboration, abstention, local HTTP dashboard endpoints, report exports and replay. Automated graph tests use scripted or mocked model responses.

Reproduction commands:

```bash
.venv/bin/python verify.py
.venv/bin/python -m unittest benchmarks.test_benchmark benchmarks.stage3.test_stage3 benchmarks.stage4.test_stage4 benchmarks.stage5.test_stage5
```

### 5.2 Deterministic practice export — all 14 cases

The following results come from the fresh local run's [manifest](../reports/practice-82745da23d16/manifest.json) and the corresponding individual diagnosis JSON files.

| Case | Finding | Final decision | First affected component | Confidence | Published primary |
| --- | --- | --- | --- | --- | --- |
| 01 | Schedule/prerequisite failure | Real incident | `shutter` | Low | Withheld |
| 02 | Catalog schema mismatch | Real incident | `star_index` | Low | Withheld |
| 03 | Join cardinality mismatch | Real incident | `crossmatch` | Low | Withheld |
| 04 | Region latency | Real incident | `sky_tiles` | Low | Withheld |
| 05 | Invalid session | Real incident | `archive` | Low | Withheld |
| 06 | Memory exhaustion | Real incident | `stacker` | Low | Withheld |
| 07 | Gateway error | Real incident | `weather` | Low | Withheld |
| 08 | Data quality issue | Real incident | `photometry` | Low | Withheld |
| 09 | Library incompatibility | Real incident | `renderer` | Low | Withheld |
| 10 | Incomplete evidence | Insufficient evidence | Unknown | Low | Withheld |
| 11 | Contradictory readings | Real incident | Unknown | Low | Withheld |
| 12 | Healthy operation | No signal | None | Low (dashboard displays no confidence) | None |
| 13 | Reconciled lower sales | Technical false alarm | `ledger` | High | Source demand decline |
| 14 | Concurrent failures | Real incident | Unknown | Low | Withheld |

All 14 decisions matched their practice expectations. The nine isolated technical cases identified the expected first affected component, but published no unique technical primary cause under the deterministic confidence threshold. Case 13 established a benign explanation using source/output reconciliation.

| Practice usage measure | Observed total |
| --- | ---: |
| Cases | 14 |
| Evidence calls | 123 |
| Model calls | 0 |
| Input/output tokens | 0 / 0 |
| Summed investigation wall time | 0.018 s |

The elapsed total excludes fixture generation, ZIP creation and server startup. These public development fixtures use simplified, hand-authored telemetry and cannot measure generalization to unseen incidents.

Local export: [practice.zip](../reports/practice-82745da23d16/practice.zip). Runtime evidence and generated reports are local and Git-ignored.

### 5.3 Actual local model inference

On 28 December 2026, the dashboard completed a real Case 01 run after starting Ollama. It displayed `Complete · Ollama · qwen2.5:7b` and a duration of **14.91 seconds**. The status was Problem detected, severity Medium, confidence Medium, first affected component `shutter`. The supported cause was that required earlier tasks were unfinished (3 of 4 completed). The alternative that all tasks completed successfully was weakened by the failed shutter and skipped sky map. The UI displayed zero of 48 map sections. The detailed model usage JSON for this browser run was not retained in the report folder.

A separate fresh schema-mismatch investigation was run on this revision using `benchmarks.verification_live` with fallback disabled. This is a controlled synthetic schema defect where the required `unit_price` field is absent from the delivered data.

| Measurement | Observed result |
| --- | --- |
| Model and mode | Local `qwen2.5:7b`, `langgraph_llm` |
| Model classification / application decision | Real incident / Real incident |
| Severity | High |
| First affected component | `transformation` |
| Verified primary cause | Missing required fields: `unit_price` |
| Confidence | Medium (75/100) |
| Graph rounds / model calls | 1 / 2 |
| Evidence calls / model-directed tool calls | 9 / 4 |
| Input / output tokens | 4,189 / 322 |
| Active context window | 4,096 tokens per request |
| Agent wall time / end-to-end benchmark time | 16.259 s / 16.509 s |
| External services / fallback / model injection | None / Disabled / False |

The cited configuration and source records established the missing field, while execution records confirmed the failed transformation. The resulting warehouse skip was identified as inferred downstream propagation. The schema-change history remains a gap. The published primary matches this synthetic incident's intended fault. See the [raw schema evaluation JSON](../reports/status-566c3a2-schema/schema.json) for the evidence, hypotheses, trace and usage, including prompt and playbook hashes.

Reproduce in a new output directory with `python -m benchmarks.verification_live reports/new-schema-evaluation --group schema`. These two successful live demonstrations establish that the running local inference and verification path can complete on representative inputs. The full 14-case real Ollama suite was not rerun for this status report, and no live-model accuracy percentage is claimed.

## 6. Running this version

From the repository root:

```bash
# Install optional AI dependencies in the Python environment
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-ai.txt

# Terminal 1: run Ollama and ensure the local model is available
ollama serve
# In another terminal if the model is missing:
ollama pull qwen2.5:7b

# Terminal 2: generate practice reports and launch the dashboard
.venv/bin/python showcase.py --serve
```

Open <http://127.0.0.1:8088/> and choose a numbered case, then click Run for model-backed investigation.

Other entry points:

```bash
.venv/bin/python demo_level01.py --scenario schema
.venv/bin/python demo_level01.py --scenario schema --agent langgraph --model qwen2.5:7b
.venv/bin/python investigate.py --bundle /path/to/incident
.venv/bin/python investigate.py --watch
.venv/bin/python -m benchmarks.verification_live reports/new-live-evaluation
```

## 7. What is implemented and what remains

| Capability | Status |
| --- | --- |
| Alert ingestion, normalization and correlation | Implemented for supported bundles and normalized streams |
| Synthetic data platform and nine failure domains | Implemented and exercised by regression tests |
| Deterministic diagnosis | Implemented |
| LangGraph, local inference and evidence retrieval | Implemented and demonstrated |
| Evidence grounding, conflicts and uncertainty | Implemented with bounded checks and documented limitations |
| Dashboard and offline report exports | Implemented and verified |
| Live monitor and watcher | Implemented for local completed batches |
| Real vendor connectors and arbitrary-format ingestion | Integration work pending authorized inputs and endpoints |
| Hidden/real-world incident evaluation | Pending independent evaluation |
| Remediation recommendations, risk and fix validation | Level 2 development pending |
| Persistent approval package and human approval actions | Level 2 development pending |

## 8. Known limitations and Level 2 handoff

- The practice cases are public synthetic regression fixtures. Independent blind incident cases are necessary to measure diagnosis accuracy and robustness across varied evidence designs.
- A correct incident decision or affected component does not establish a correct unique root cause. The verifier can abstain even when an engineer could infer a plausible explanation.
- Evidence tools cover normalized bundle records. Actual repositories, cloud metadata, deployments and configuration versions require authorized read-only adapters and richer snapshots.
- Current confidence values are heuristic indicators. The verifier checks recognized structured claims, so valid mechanisms outside its supported predicates can remain unresolved.
- The isolated replay in `simulator/replay.py` evaluates a fixed two-record SQLite publication workload. Its results apply to that model and cannot establish a production remediation outcome.
- The dashboard is a local single-user demonstration. Persisting approval decisions, reviewers and revisions requires new Level 2 storage and workflow implementation.
- Reproducibility is supported by reported settings and usage, but LLM output and runtime can vary between executions. Peak CPU and memory were not measured in this status review.

The Level 2 handoff should reuse the Level 1 diagnosis, structured evidence and dependency graph as input to the remediation planner. Add independent technical validation, risk assessment, revisioned approval packages and human approve/reject/request-investigation controls. Proposed changes must remain advisory and the system must end at the approval gate.

## 9. Source and reproduction references

- [Repository README](../README.md) — prerequisites, inputs, outputs and usage.
- [Level 1 design](../DESIGN.md) — architecture and original design constraints. Some details describe earlier iterations, so implementation descriptions above follow the current code.
- [Member 4 integration and submission guide](MEMBER_4.md) — dashboard walkthrough, usage and practice cases. Its earlier test counts are superseded by the rerun in this report.
- [Live benchmark runner](../benchmarks/verification_live.py) — real local model evaluation with practice, schema and randomized fresh case groups.
- [Technical design document](Technical%20Design%20Document.docx) — submission design artifact.
- [Incident stream contract](STREAM.md) — normalized telemetry and evidence mapping.
