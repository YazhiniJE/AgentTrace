# AgentTrace Level 2

The Level 2 workflow extends the existing Level 1 diagnosis into an evidence-backed, read-only remediation recommendation and human approval package.

## Run

Use `./setup.sh` for the dashboard or `./setup.sh --check` for the project and benchmark suites. See the README for the live watcher walkthrough. The historical evaluation below covers earlier builds.

The schema demo includes a producer declaration in `source_manifest.json` with required and delivered field names, meaning, unit and owner. The agent checks the mapped input against the contract, counts and completed-order revenue before recommending a mapping. The captured file path comes from platform metadata. Missing or inconsistent declarations require further investigation. Case 16 uses filter cardinality telemetry. If a captured single-table SQL query contradicts a join failure, Level 2 records the conflict and withholds the patch.


Use Python 3.12. The offline path uses the standard library. Install the optional AI and SQL parser dependencies for the local model and SQL validation.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-ai.txt
ollama serve
# In another terminal, if needed:
ollama pull qwen2.5:7b
.venv/bin/python showcase.py --serve
```

Open <http://127.0.0.1:8088/>. Click Run on a numbered case to investigate and generate an approval package. Case 02 contains a captured schema rename incident and Case 15 adds a captured configuration change. Remediation displays the recommendation, supporting evidence, target, technical checks, risks, alternatives, validation and rollback. Approval displays the pending package and supports approve, reject and request further investigation.

The dashboard only listens on loopback. The reviewer name is self-entered for the local demonstration. A deployed multi-user service would need authenticated identities and role enforcement. Approval records a human decision, and the investigated systems remain read-only.

## Architecture

```mermaid
flowchart TD
    L1[Level 1 diagnosis] --> P[Remediation planning and scoped target inspection]
    P --> V[Independent evidence and static verification]
    V --> S[Local model ranks eligible actions]
    S --> R[Risk and dependency impact]
    R --> A[Versioned approval package]
    A --> H[Engineer review]
    H -->|Approve or reject| X[Record decision]
    H -->|Request investigation| L1
```

The planner builds alternatives from the diagnosed failure domain and current evidence. The local model ranks eligible choices using structured JSON and a separate model budget (45 seconds). If a model selection fails, the package explicitly records the failure and requests investigation rather than promoting a change. Healthy and false-alarm cases monitor, and unresolved or conflicting causes request more evidence without a model selection. The deterministic mode uses the same technical checks and prioritizes evidence-bound patch proposals over conditional recovery advice.

`remediation/tools.py` reads additional recent-change metadata using the existing scoped evidence reader. For an explicitly provided target snapshot it binds the affected component and batch, records source hashes, and checks captured revision metadata. `remediation/verifier.py` independently validates references, cause and target, revision linkage, nonempty diffs and syntax where applicable. A static check establishes syntax and evidence consistency only. It does not establish the effectiveness of a fix. `remediation/impact.py` produces qualitative risks and observed/potential affected components. `remediation/graph.py` combines these stages using LangGraph for model-backed runs and a standard-library path offline.

SQLite stores each package revision and approval decision under `reports/approvals.sqlite3`. The package digest binds the content and revision. Decisions are transactionally recorded, repeated identical decisions are idempotent, and stale or conflicting decisions are rejected. Request investigation, enter a question and select **Run further investigation** to create a new pending revision. Reviewer comments guide the investigation as untrusted context. The follow-up compares the diagnosis, recommendation and evidence hashes with the prior revision, cross-checks measurements against service logs and shows remaining gaps. The live dashboard checks the current published incident while its identity matches.

For practice cases, **Add evidence for this practice case** accepts a sanitized JSON object of additional `logs` or `observations` arrays using the normalized fields in Evidence. Records must refer to the same batch and a component in the run, within 15 minutes of completion. The reviewer can also supply new SQL test `cases` with `input` and `expected` rows for Case 16. The review retains earlier additions in the same approval lineage. Case 16 automatically expands its three initial tests to six, including boundary-only, empty-result and ordering checks. These are synthetic tests. If the evidence still supports the same action, the new revision explains why.

Each saved package contains embedded Level 1 diagnosis, evidence, recommendation, alternatives, technical checks, action risks and dependency impact, validation and rollback, trace, usage, and review history. JSON, standalone human-readable HTML, trace and usage are exported together. The model usage is declared separately for RCA and remediation. No system change is applied or authorized by the agent.

### FixRank and CRT integration

The original `fixrank-crt` branch (commit `4eab622`) supplies FixRank, a 100-tree random forest, and CRT, a deterministic CSV schema candidate tester. FixRank retrains the same model from its 18 versioned synthetic examples with seed 42. The local scikit-learn dependency is installed by `./setup.sh`. The original pickle artifacts are unnecessary.

After the existing verifier determines eligible options, FixRank scores the options that match a known training category. It abstains on conflicting or unsupported diagnoses and incomplete evidence, except that a passing CRT contract permits ranking the specific checked schema mapping while preserving any RCA evidence gaps. Scores are ranking hints for the existing remediation selector, with no authority to promote rejected candidates. They are not independently calibrated success probabilities. Verified isolated patch outcomes still govern patch selection.

For a scoped schema incident with captured source, configuration and manifest, CRT compares the unchanged CSV, an empty-field addition and the declared rename. It rechecks the source hashes, producer semantics, schema, field constraints, row count and source revenue on in-memory copies. An existing schema-mapping recommendation must pass CRT. The SQL, Python and JSON counterfactual validators remain available for exact patch proposals. No system mutation is performed.

The existing Remediation tab and printable package include FixRank candidate ranking and CRT repair comparison sections. Unavailable or inapplicable checks are identified explicitly. The JSON approval package and Activity trace record scores, checks and their evidence references. Case 02 uses the captured commerce schema mismatch to demonstrate schema CRT. Case 16 exposes the existing isolated SQL acceptance results for each tested candidate through the CRT comparison. These are shared verification results, not separate independent executions.

## Optional remediation target snapshot

Add `remediation_targets.json` to an authorized normalized incident bundle only when actual current and prior source/configuration snapshots are available and approved for local inspection. Use the exact batch/component identity and captured revision identifiers. The corresponding `changes.json` record must establish the revision transition, linked to the cited root-cause evidence or a one-field JSON delta independently corroborated by an observed deviation before the failure. Example for a synthetic configuration change:

```json
[
  {
    "component": "renderer",
    "batch_id": "batch-42",
    "repository": "synthetic/observatory",
    "path": "renderer/settings.json",
    "language": "json",
    "current_revision": "r7",
    "previous_revision": "r6",
    "current": "{\"library_major\": 7}\n",
    "previous": "{\"library_major\": 6}\n"
  }
]
```

The repository and file fields describe the target. The agent reads only the supplied bounded snapshot, and never resolves these fields to a filesystem location. Python AST, JSON parsing and SQLGlot are supported for static validation. The optional snapshot has format and secret/injection checks. Supply already sanitized content, since simple pattern-based masking cannot guarantee detection of arbitrary sensitive material. Unsafe or missing snapshots prevent exact-patch recommendations. A prior revision can be proposed for review but its production compatibility and recovery behavior require independent engineer validation.

## Other commands

```sh
# All 14 Level 1 practice cases plus the Level 2 configuration case, deterministic packages
.venv/bin/python level2.py --all --output reports/level2-offline
# One real model case
.venv/bin/python level2.py --case schedule --model qwen2.5:7b
# Authorized incident bundle
.venv/bin/python level2.py --bundle /path/to/bundle --model qwen2.5:7b
# Isolated SQLite simulator. Runs only the known local experiment.
.venv/bin/python level2.py --replay
# View an existing stored package or record a review decision
.venv/bin/python level2.py --review PACKAGE_ID
.venv/bin/python level2.py --review PACKAGE_ID --decision investigate --reviewer Engineer --comment 'Confirm deployment history'
# Generate a new revision for the same incident with updated authorized evidence
.venv/bin/python level2.py --bundle /path/to/bundle --parent PACKAGE_ID --model qwen2.5:7b
```

Use the same `--output` directory when reviewing or revising a package. Store generated packages outside the incident input/session. Marking a recommendation approved does not execute its validation plan or apply its patch. The replay evaluates the known local publication model and records observed outcomes and minimal restoring sets only for that simulator.

## Tests and limitations

Run `python verify.py` and the existing benchmark suites from the README. Level 2 tests cover all 14 practice packages, evidence-bound proposed diffs, snapshot confinement and secret rejection, review revision lifecycle, stale approvals, persistence and HTTP origin boundaries. Synthetic inputs and scoped normalized captures support local evaluation. Actual GCP, repository and production service integrations need authorized data adapters and credentials. Exact proposed patches depend on source snapshots and causal change evidence. Generic advisor recommendations and untested validation plans must be interpreted as such; hidden/production remediation correctness has not been established.

### Verification run on 29 December 2026

| Check | Result |
| --- | --- |
| Project regressions, including Level 2 | 121/121 passed |
| Offline benchmark stages | 20/20 passed |
| Public Level 1 practice cases through Level 2 real Ollama API | 14/14 generated pending packages, 39 total model calls (30 RCA and 9 remediation selection), 211.50 s summed end-to-end elapsed |
| Nine isolated technical practice faults | 9/9 verified technical causes at medium confidence. Eight conditional recovery recommendations and one further-investigation recommendation for provider latency |
| Incomplete, conflicting and concurrent practice cases | 3/3 withheld a unique cause and recommended further investigation |
| Healthy and reconciled demand cases | 2/2 recommended monitoring |
| Randomized fresh synthetic incidents | 4/4 expected affected-component or abstention outcomes, including two evidenced faults and two negative controls. One evidenced fault received conditional recovery advice; the other received further-investigation advice |
| Case 15 configuration snapshot | Real Ollama RCA and candidate selection proposed `renderer/settings.json` change from library major 7 to 6, passed evidence and static checks, 2 RCA calls and 1 remediation call. Agent durations 11.821 s and 2.494 s respectively. Behavioral validation remains unexecuted |
| Isolated counterfactual experiment | Eight trials, only restoring both pool and gateway conditions formed a minimal restoring set for the known two-row model |
| Browser end-to-end | Rendered actual recommendations and configuration diff. Requested more investigation, generated revision 2, approved and restored persisted state after reload, and rejected a separate synthetic package. No browser JavaScript errors during these checks |
| Investigated system mutations | Zero changes applied in all recorded packages |

The 14-case evaluation ran before the supplemental target lookup and Case 15 UI were added. Final regressions, randomized case checks, the enriched configuration-snapshot run and browser tests exercised the subsequent implementation. The cases are synthetic and share a normalized evidence vocabulary. These results establish functional behavior for the tested inputs, not accuracy on hidden incidents or live infrastructure.

Local artifacts (Git-ignored): [14-case live results](../reports/level2-live-results.jsonl), [fresh-case results](../reports/level2-fresh-cases/manifest.json), [Case 15 package](../reports/approval-7b3789885c2d4253b033be2646a50712-r1/approval.json), [Case 15 dashboard](../reports/level2-patch-dashboard.png), and [Case 15 approval screen](../reports/level2-patch-approval.png).

## Enhanced remediation intelligence and counterfactual validation (29 December 2026)

The planner now supports new source replacements from the local model and a bounded structural repair search. Unlike the earlier candidate-selection-only path, it can propose changes absent from any prior revision. The generator receives the current sanitized source, RCA, and one public acceptance example. The independent verifier receives all supplied acceptance cases. The bounded search changes configuration values, individual Python expression operations, SQL predicates, columns, DISTINCT and limits using the public example alone. It tries at most 160 source mutations and retains at most eight public matches. Candidate generation and the independent verification step have distinct trace events. If no proposal passes the scoped contract the package recommends further investigation.

A supplied `remediation_validation.json` record must bind to the captured batch, component, repository, file and current revision. A target may omit `previous` and `previous_revision` when history is unavailable. Example for a query:

```json
[
  {
    "component": "stock_query",
    "batch_id": "sample-16",
    "repository": "synthetic/stockflow",
    "path": "queries/availability.sql",
    "current_revision": "rev9",
    "kind": "sql",
    "spec": {},
    "cases": [
      {"input": {"inventory": {"columns": ["sku", "quantity"], "rows": [[1, 3], [2, 4], [3, 9]]}}, "expected": [[2], [3]]},
      {"input": {"inventory": {"columns": ["sku", "quantity"], "rows": [[4, 1], [5, 4], [6, 10]]}}, "expected": [[5], [6]]}
    ]
  }
]
```

Use independently authored sanitized synthetic examples and expected outputs. Only the first acceptance case is exposed to the generation/search stage. The verifier runs the current captured source and each proposed replacement over the whole contract. A proposal is admitted only if the current behavior reproduces at least one failure, the proposed behavior passes every supplied case, and previously passing cases still pass. For generated changes, the target, causal references, safe source, bounded diff and behavioral contract must all pass. Validated proposals are ranked by changed-line count. The production risk remains subject to engineer review.

Supported isolated checks:

- SQLGlot parses one read-only query. SQLite executes it against bounded, parameterized in-memory fixture tables. An authorizer allows only SELECT, permitted table reads and a small function allowlist. Limits bound source, output and virtual-machine instructions. No attached database, external service or mutation operation is authorized.
- Python is parsed into an AST for a single `transform(row)` with one return expression. The interpreter implements bounded arithmetic, comparisons, dictionary lookups and explicitly allowed pure math functions. It never uses `eval`, `exec`, imports or arbitrary function calls.
- JSON configuration is evaluated using a declared synthetic operation (`scale`, `minimum`, `maximum`, `offset`, `limit`, `equals`) on bounded numeric inputs. Generated edits preserve unrelated keys. The operation is a specific model of the workload supplied by the fixture, not a general infrastructure emulator.

The updated dashboard provides a before/after validation summary, exact measured outputs for each acceptance case, evidence links, and a concise decision overview in the Approval tab. Case 16 demonstrates a previously uncaptured SQL repair. The `/evaluation` view reads the actual stored results from the 36-case evaluation and links to the exported human-readable package for each completed case.

### Run the evaluation

```sh
.venv/bin/python -m benchmarks.level2_unseen reports/new-evaluation --model qwen2.5:7b --seed 925137
```

Use a new output directory. The generator produces 36 new synthetic cases (18 repair tasks across SQL, Python and JSON, nine isolated service/domain failures, and nine healthy, uncertainty, simultaneous failure, injection or unsafe-target controls). The answer key is stored outside the incident bundles. Each repair case has three supplied acceptance examples and a fourth evaluator-only held-out example. The evaluation checks final incident decision, component or justified abstention, action, full-contract behavior, independent held-out output and immutable source hashes. A correct advice result can be conditional recovery or responsible further investigation, while a correct repair requires a selected passing proposal and a correct held-out output. These are different measures. The benchmark families were authored during development and share supported telemetry semantics, so they provide a functional generalization test on new fixture instances rather than independent hidden or production evaluation.

### Historical expanded evaluation

The 36 core cases completed with 36 expected outcomes, including 18 validated repairs. Four additional stress cases exercised a two-table join, SQL aggregation, multi-edit Python defect and unsupported config operation. Two of three repair tasks passed and the unsupported workload correctly requested investigation. The one multi-edit miss was preserved. A bounded second-edit beam was added, and two fresh multi-edit cases then passed both their supplied acceptance contract and evaluator-only holdout. The entire process recorded 42 completed packages, 42 correct incident decisions, 42 expected affected components or abstentions, 41 expected recommendation outcomes, 22/23 validated repairs and 42 unchanged input bundles. The final complete regression suite passed 126 tests plus 20 offline benchmark tests. A newly created virtual environment also installed the AI dependencies and completed a real SQL repair run.

View [the historical evaluation report](LEVEL_2_EVALUATION.md) and [four-page technical design](LEVEL_2_TECHNICAL_DESIGN.docx). The cohorts were tested on successive development builds, and the final follow-up and regressions verified the enhanced multi-edit capability. The dataset consists of project-authored synthetic cases.
