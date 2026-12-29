# AgentTrace Level 1 final audit

29 December 2026 · Local Ollama Qwen 2.5 7B · Read-only investigations

## Baseline

Both original folders remain intact. Each contains 19 investigations and a randomized answer key. The first run lost contradiction and concurrent to timeouts and recorded 31 blocked arguments. In v2, incomplete also timed out. The 26 recorded blocks in v2 included 13 log queries, 11 change queries and one each for diagnostics and data quality. Timed-out files contained only an error and elapsed time, so their block counts are unknown.

The v2 baseline reported 12/12 correct technical causes, 4/4 randomized cases and no unsupported published technical diagnoses. The five-case retest below does not remeasure those full-suite rates.

## Changes

- A request timeout or exhausted investigation budget now returns a partial report with status `timeout`, the deadline category, evidence ledger, trace, completed hypotheses or reviews, and usage. Independent checks supply incident triage. The interrupted review has no model classification, published primary, causal chain or fallback diagnosis. The HTML review marks the timeout.
- The old schema accepted arbitrary service and time-range strings despite fixed component IDs and batch-only scope. Historical flags did not store the offending values. Local decoding now offers only named read-only views with unread inputs, at most three requests, and an empty list when none remain. The dispatcher validates keys, types, scope and intervals and skips duplicate reads. Existing allowlists, projections and budgets remain in place.
- A low score triggers a check for new evidence before another inference round. A classification disagreement or invalid citation can still warrant one correction when enough time remains based on measured inference cost. Another vote alone cannot settle conflicting observations or independent faults.
- Independent evidence checks retain conflicts and distinct branches. Neither can nominate a primary by itself. Citation checks, typed predicates, source reconciliation and the 70/100 publication threshold remain in force.
- The live runner accepts ordered, deduplicated `--cases`, rejects unknown names, refuses existing output folders and records blocked counts. No deadline increased. Dashboard cases retain 120 seconds and the standalone schema path retains its original 600 seconds.

## Live verification

The first targeted run in `reports/final-audit-v3` finished contradiction and concurrent in 70.812 and 85.157 seconds. Incomplete retained a partial report after 126.172 seconds including setup. Its first verifier disagreed with independent triage and emitted an invalid domain. The second pass had no new evidence. This prompted the domain constraint, narrower tool choices and measured retry budget.

Targeted invocation from the project root

```powershell
.venv/Scripts/python -m benchmarks.verification_live reports/final-audit-v4 --cases incomplete contradiction concurrent schema demand
```

Use a new output directory for repeat runs. Each case file includes the ledger, citations, guardrail flags, model identity, per-call usage and elapsed wall time. Scores measure coverage for a single cause. Zero indicates no verified primary.

| Case | v2 seconds | Final seconds | Decision | Primary cause | Score | Records | Calls | Blocked |
|---|---:|---:|---|---|---:|---:|---:|---:|
| [incomplete](reports/final-audit-v4/incomplete.json) | 120.078 timeout | 69.468 | insufficient_evidence | None | 0 | 6 | 2 | 0 |
| [contradiction](reports/final-audit-v4/contradiction.json) | 120.063 timeout | 62.938 | real_incident | None | 0 | 8 | 2 | 0 |
| [concurrent](reports/final-audit-v4/concurrent.json) | 120.078 timeout | 52.094 | real_incident | None | 0 | 9 | 2 | 0 |
| [schema](reports/final-audit-v4/schema.json) | 130.859 | 103.218 | real_incident | Missing required fields: unit_price | 75 | 14 | 2 | 0 |
| [demand](reports/final-audit-v4/demand.json) | 84.86 | 60.329 | technical_false_alarm | Source revenue declined | 90 | 7 | 2 | 0 |

All five returned the requested local model identity with no injected model or external service. Model classification agreed with independent triage in each file. The two controls each had two blocked requests in v2 and zero in v4.

- Incomplete retained the unknown execution record and abnormal reading without claiming a failure mechanism.
- Contradiction preserved both simultaneous HTTP readings in E-observations-001 and E-observations-002. The failed run established an incident while the measurement conflict prevented attribution.
- Concurrent retained two independently checked branches. Archive recorded session_valid=0 and stacker recorded three out-of-memory kills. Each finding links its own observation and log to the run and topology. The downstream skip remains separate.
- Schema cited E-config-001, E-source-001, E-run-001 and E-logs-006. Demand retained the reconciled revenue decline and its source, manifest, metrics and run citations. Both controls matched v2 causes and scores.

## Randomized live verification (v6)

All **4/4** reports matched the local `reports/final-audit-v6/key.json`. Each named component matched `diagnosis.first_affected_component` and appeared in the published primary cause. Both null entries had no first affected component, primary cause or causal chain.

| Case | Expected component | Published finding | Score | Seconds |
|---|---|---|---:|---:|
| `6356a71c8c` | `water_meter_a9da4d` | Field types violated the data contract | 75 | 79.219 |
| `ff4647105d` | `null` | No verified primary cause | 0 | 74.593 |
| `fbd8217a08` | `null` | No verified primary cause | 0 | 75.344 |
| `14883fdca6` | `dispatch_8a1a87` | Regional service exceeded its deadline | 75 | 70.391 |

The model and independent triage classified all four as `real_incident`. The key checks attribution only. Each case completed with two local `qwen2.5:7b` calls, no injected model, no external services, no timeouts and zero blocked requests.

## Regression results

- 130/130 passed with `python -m unittest discover -s tests`.
- 21/21 passed with `python -m unittest discover -s benchmarks -t .`.
- New checks cover a request timeout after candidate generation, expiry before inference, HTML partial status, duplicate and malformed arguments, targeted selection and overwrite protection. Final report checks confirmed all primary, chain, conflict and independent-fault references resolve to retained evidence.

## Limitations and readiness

The requested Level 1 checks passed. Ready for Level 2 planning, subject to review. No Level 2 implementation or automated intervention was added.

These are single local measurements. CPU load, context size and generation length can change timing. The previous round is an estimate for retry scheduling. Timeout recovery preserves completed stages in memory and excludes unfinished response text. It does not recover from process termination. The v4 targeted and v6 randomized runs did not repeat the full 19-case suite. Repeat the full suite before broader rollout. Local JSON reports under the ignored reports directory remain available in this workspace.
