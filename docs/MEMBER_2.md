# Level 01 evidence and failure simulation

For live platforms use [one shared monitoring stream](STREAM.md). The named domains below are optional simulator fixtures. Replay two different platforms together with `python investigate.py --stream < examples/telemetry.jsonl`.


## Reproduce a case

Run these from the project root. The default deterministic investigator works offline with the Python standard library.

```bash
python main.py list-scenarios
python demo_level01.py --domain banking --scenario permission_denied
python demo_level01.py --domain saas --scenario api_rate_limit
python demo_level01.py --domain cloud --scenario bigquery_outage
python main.py live --domain healthcare --scenario column_renamed --cycles 3 --interval 1
python -m unittest discover -s tests -v
```

Open the printed review.html and follow the evidence references in diagnosis.json. In the banking example the settlement view goes stale. The reconciler reports a change in write_granted from 1 to 0 and logs a failure. The run shows settlement was skipped. The evidence does not establish who changed access or why. In the healthcare replay the three batches should yield zero, one and zero alerts.

For the original CSV scenarios such as schema, missing and demand_dip, omit --domain. New probes default to ecommerce. Banking, healthcare, SaaS, cloud and commerce are synthetic three-stage topologies. They share one workflow engine. None processes real customer data.

## Coverage

| Class | Scenario names | Evidence source |
|---|---|---|
| Pipeline | job_timeout, upstream_failure, missed_schedule | Scheduler |
| Schema | column_renamed, type_changed, field_removed | Catalog comparison |
| SQL | sql_syntax_error, incorrect_join, invalid_aggregation | In-memory SQLite |
| Cloud | bigquery_outage, quota_exceeded, regional_degradation | Provider health |
| Access | permission_denied, expired_token, connection_timeout | IAM or network |
| Infrastructure | disk_full, memory_exhaustion, incorrect_config | Host or configuration |
| API | api_rate_limit, api_error, api_timeout | Gateway |
| Quality | duplicate_records, null_values, distribution_shift | Local profiling |
| Code | python_exception, dependency_mismatch, logic_error | Runtime |

SQL runs against two in-memory rows. Python computes contract, quality, arithmetic and exception probes. The rest use prescribed readings, including library version mismatch. A failed invariant blocks publication even when a query succeeds. Events, timestamps, deployment metadata, failure logs and downstream steps are synthetic. Timings represent ordering only. No external outage or permission change is performed.

## Use with another workload

Start with a new immutable bundle directory. Supply platform.json with component IDs and upstream/downstream edges, run.json with a batch ID, status and steps, and alerts.json identifying the affected component. Supply logs.jsonl and observations.json for the same batch. For example, a gateway snapshot in observations.json could be

```json
[{"source_kind":"gateway","component":"sensor_feed","batch_id":"run-42",
  "timestamp":"2026-12-01T10:00:01Z",
  "baseline":{"http_status":200},"reading":{"http_status":429}}]
```

A separate line in logs.jsonl would be

```json
{"component":"sensor_feed","batch_id":"run-42","timestamp":"2026-12-01T10:00:02Z","level":"ERROR","event":"failed","error_type":"TooManyRequests"}
```

Use one recognized measurement per snapshot. The collector retains the allowed attribute and paired values, dropping extraneous fields and class hints. Legacy normalized comparisons remain supported. Use sanitized input and immutable storage. To add another source, extend agent/telemetry.py, define a directional check in agent/measurements.py and add both a positive and a negative test. New topologies can use any valid component identifiers. Add a demo topology in simulator/incidents.py only when simulation is needed.

The investigator requires an upstream or directly affected failed step, matching batch and component, a qualifying measurement and a separate subsequent failure log within 15 minutes. It cites the records, reports observed failed and skipped stages separately from possible downstream exposure, and preserves low confidence. A failed run can remain a real incident even when the cause is unknown. No scenario key is passed into investigation. The class mapping is rule-based.

## Read-only views

The graph exposes query_logs, get_recent_changes, get_metrics, get_dependencies, get_config, get_deployments, get_schema, get_data_quality, get_api_history, get_service_health, get_execution_history and get_diagnostics. Each accepts an optional service and inclusive ISO start and end. Untimed rows are excluded from time filters. Batch aggregates require wildcard service. Configuration and execution views narrow topology and steps for a named service. Prior history is limited to the previous simulated run when present and within incident scope. Exception frames retain only depth and line number. The model sees accumulated returned evidence and initial scoped alerts and topology. Filters narrow individual calls and do not erase earlier context. Six dispatches per investigation remain available.

## Test report

The Python 3.12 suite with requirements-ai.txt installed exercises the original safeguards, scripted graph, all 27 probes on five topologies, renamed components, irrelevant domain hints, missing and conflicting evidence, stale runs, time and component filters, stack frame projection, dashboard and recovery. Run the matrix alone with

```bash
python -m unittest discover -s tests -p test_workloads.py -v
```

All 135 deterministic combinations returned the expected class and first failed component with low confidence. This checks the known synthetic vocabulary. It does not measure unseen production accuracy, live provider behavior or real LLM reasoning. See AUDIT.md for outstanding project-wide findings. No remediation is executed.
