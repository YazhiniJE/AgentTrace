# Incident Intelligence — Level 01 design

## Goal and architecture

A downstream signal is not the root cause. The framework receives an abnormal
signal from a completed batch or polls the local live monitor. The monitored
platform is separate from the investigator. Only structural evidence reaches
the diagnosis engine, never the selected simulator scenario.

```text
Source → Ingestion → Transformation → Warehouse → Sales report
                                                    |
                                              Abnormal signal
                                                    |
                                         Read-only bundle adapter
                                                    |
                                      Observe + validate + group
                                                    |
                ┌──────────── Plan / retrieve evidence ◄──────────┐
                │                       |                          │
                └────────── Hypothesis state evaluation ──────────┘
                                        |
                           Diagnosis + causal evidence + uncertainty
                                        |
                         JSON + HTML + event trace + usage declaration
                                        |
                                  Engineer reviews
```

The user may choose an offline deterministic baseline or an explicitly approved
local model for choosing the next query. A local model cannot generate facts,
choose an unlisted tool, execute code, or alter the deterministic diagnosis.

## Roles and data flow

- **Observer:** `investigate.py` reads a completed run from the local runtime
  pointer, a specific directory or a polling watcher. `EvidenceStore` normalizes
  evidence into stable IDs, original relative filenames, record indices and
  SHA-256 source hashes.
- **Detector:** `agent/workflow.py` groups related signals in the same batch using
  upstream/downstream reachability. It validates run status, freshness, configured
  SLA and expected/actual row counts, or checks typed deviation/failure evidence.
  Demand dips that match complete source data are technical false alarms.
- **Investigator:** Generates class-specific hypotheses and repeatedly queries
  relevant, unread evidence through a constrained planner. Each iteration logs
  the selected tool, actual evidence references and hypothesis changes. A budget
  or exhausted available evidence terminates the loop.
- **Diagnoser:** Structural contracts support or weaken hypotheses. The agent
  refuses to select a unique root cause if strong hypotheses tie; confidence is
  ordinal evidence coverage, not a probability. Generic structured comparisons
  suggest possible mechanisms at low confidence only. Severity combines verified
  SLA breach with criticality and observed failure; inferred downstream
  components are explicitly potential blast radius.
- **Reporter:** A one-screen summary plus expandable detail, anchored evidence
  references, JSON, trace and usage. It creates new report files outside the
  investigated bundle/session, never modifies the evidence. State ends at
  engineer review. Level 02 remediation, approve/reject/resume workflow and
  execution are not provided in this Level 01 build.

## Investigation templates

The trusted `agent/playbooks.json` declares class IDs, domain labels, hypothesis
descriptions, mode and allowed evidence kinds. The native evaluation compares
schema, independently manifested count/revenue, constraints, failed execution
steps and delivery status. The generic structured mode needs a typed deviation
with expected vs actual values and a distinct, later failure observation on a
related component; it cannot prove causal mechanism without additional evidence.
The generic fallback retrieves available evidence, preserves the timeline and
explicitly lists gaps. Add a template in structured mode and normalize connector
records to its domain; no mapping of filenames, practice case IDs or raw exception
strings to known root causes is used. Extend native checks for richer evidence
when needed. Tests cover six heterogeneous structured classes and the native
simulator cases, not arbitrary vendor bundle formats.

## Boundary and reproducibility

Read-only tools are allowlisted, path-confined and size-bounded; source customer
rows are summarized, free-form text suppressed, sensitive keys and common
secret patterns masked, instruction-like content flagged. No shell calls,
arbitrary source paths, mutations, network collectors or raw evidence LLM input.
The optional Ollama client sends only enum-level planning context to local
127.0.0.1, rejects redirects and cloud-tagged models, and falls back on error.
Run an approved local model in an offline/approved environment; upstream
sanitization remains necessary. Source text is untrusted even when flagged.

Default execution has no model and can be reproduced with Python 3.10+. The
optional model name, returned model identifier, seed (42), temperature (0),
model/tool-call counts, provider token counts when available and elapsed wall
time are recorded. The prompt is versioned in `agent/planner.py`; the playbook
digest is emitted. Pin the installed local model artifact/digest in the
hackathon environment for stronger reproducibility. Results may differ in
timestamps, session IDs and durations, and local model planning can vary.
No external services are needed in offline mode. Standard library only;
no third-party dependency licensing requirement.

## Known limitations and next work

- Synthetic local platform and JSON bundle format, not enterprise telemetry;
  actual vendor adapters require authorized read-only integration.
- LLM currently plans queries among known templates; it does not perform
  free-form semantic RCA on arbitrary logs or code. This intentionally favors
  traceability and a deterministic baseline. The actual local LLM has not
  been exercised in the build environment; transport is mocked in tests.
- Generic observation adapter uses normalized typed facts rather than automatic
  parsing of provider logs; source-kind independence must be verified upstream.
- No actual GCP/API/SQL/access/code incident environments tested; those class
  fixtures test the generic structural strategy only.
- PII redaction is conservative but not certified; no guarantee of detecting
  arbitrary sensitive values in arbitrary structured strings.
- Severity and confidence are simple policies; detector grouping is limited
  to related components in one bundle, and timing uses normalized UTC strings.
- Budget is checked between operations; it is not a hardened process sandbox
  or a strict kill-time limit. The local dashboard is a demonstration, not
  multi-user production infrastructure.
