# Level 01 integration and submission guide

## Run the demo

Use Python 3.12 in the repository root. The offline path needs no installation,
model, key or external service. Run this once to generate all 14 practice
packages and start the local server.

```sh
python showcase.py --serve
```

Open [the monitor](http://127.0.0.1:8088). Use **Test case** to switch
between all 14 demos and the live monitor. The dashboard prepares synthetic
cases in a temporary workspace at startup using the deterministic agent.
Switching cases leaves the live batch unchanged and makes no model calls.
Only the live monitor refreshes, every ten seconds while details are closed.
Stop the server with Ctrl+C.

### Live AI demonstration

Select a numbered case and click **Run**. The result stays hidden until then. The local server runs
the same synthetic evidence through LangGraph and the installed
`qwen2.5:7b` model. Only the current run appears during inference.
One run at a time is permitted. Case 12 has no alert, so the graph skips
inference. There is no automatic fallback or external model request.

During a run, **Causes** shows possible explanations as the model
finishes each one. Each verdict appears once its citations have been checked.
The green light pulses when Ollama sends output. **Evidence** opens as soon
as records arrive. **Stop** or changing cases clears the current view and
disconnects the stream. The server can take until the next update to release
the model. **Activity** shows timed steps. When the run finishes,
**Summary** shows the outcome, severity, confidence and next step.
**Evidence** lists the observations in plain language. Follow a cited
sentence to highlight its source and expand it to inspect the original data.

**Less likely** means the model found some contrary evidence. **Ruled out**
requires an explicit rejection with a stated contradiction and valid citations.
**Uncertain** means the question remains open. The software checks citation
IDs. A human must still evaluate whether the facts justify each verdict.

The AI assessment and independent record checks can disagree. Inspect
**Causes** for the competing hypotheses. Switching cases or refreshing clears the result. Download the diagnosis, trace and usage before
reloading. Each **Run** starts fresh inference. If a call fails,
check that Ollama is running and the model is installed.

### Three-minute walkthrough

1. Choose **Case 14** and click **Run**. No sky map sections appeared.
   Both archive access and image stacking failed. The evidence cannot
   establish which fault caused the symptom on its own.
2. Open **Causes** and follow a citation to **Evidence**.
   Open **Activity** for the timeline.
3. Choose **Case 13** and click **Run**. Three planetarium purchases total 75 against
   250 previously. The fresh report matches the original transactions.
4. Choose **Case 10** and run it to explain why the agent withheld a cause.
5. Choose **Case 02** and run it. Show **Next steps and human review**,
   then **Usage and downloads**. The agent never applies a fix.

If Ollama or the server is unavailable, extract the full practice ZIP and open
`index.html`. Each single-case run prints a separate export. The original
full export stays intact.

## Verification record

Run `python verify.py`. For the complete suite use the optional dependencies
in a virtual environment. On macOS or Linux the following commands use the
same interpreter for installation and tests.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-ai.txt
.venv/bin/python verify.py
```

On Windows use `py -3.12 -m venv .venv` and `.venv\Scripts\python.exe`.
The runner resolves the system temporary directory before tests to preserve
the evidence reader's rejection of symlinked paths on macOS. Local HTTP
tests need permission to listen on loopback.

The updated integration run passed 112 project tests and 20 offline benchmark tests.
Automated graph tests use scripted responses and local mock transport.
The independent practice suite uses hand-authored observatory and planetarium
measurements through the stream adapter. The investigator receives only the
bundle. Expected labels live in the tests. These are now public regression
cases. Performance on hidden evaluation incidents remains unknown.

| Practice case | Expected finding |
| --- | --- |
| schedule | Pipeline predecessor count below the requirement |
| catalog | Schema type conflicts in the star index |
| join | SQL join returns 951 rows against 317 expected |
| region | Provider latency increase on the tile service |
| session | Archive session invalid |
| memory | Three memory kills during stacking |
| gateway | Weather API returns HTTP 503 |
| quality | Photometry has 19 out-of-range values |
| library | Renderer library major version changed |
| concurrent | Both upstream failures supported, no unique attribution |
| contradiction | Simultaneous gateway readings disagree, attribution withheld |
| incomplete | Insufficient evidence, no verified component |
| quiet | Threshold met, no signal |
| demand | Technical false alarm with independent reconciliation |

All nine isolated cases matched the expected component and failure domain.
The baseline treats timing alone as low-confidence evidence. The live verifier also checks the service rejection code, measured value, limit, failed step and event ordering. An additional
test randomizes a component identifier and verifies that a reading after
the failure loses causal support. Removing the independent manifest also
prevents false-alarm clearance. The tests cover injection flags, omission of
secrets and personal data, invalid citations, blocked tools, input immutability,
link rejection, duplicate alerts, report integrity, stale links and human review.

## Reproduce the live checks

Use a fresh output directory for each run. Start the local Ollama service
with the downloaded Qwen 2.5 7B model available, then run

```sh
.venv/bin/python -m benchmarks.verification_live reports/live-review
```

Use `--group practice`, `--group schema` or `--group fresh` to run one group.
The practice group follows the dashboard's streaming path and 120-second
budget. The separate contract and fresh cases use the graph's default budget.
The fresh set uses randomized identifiers and readings in new three-stage
workflows. Two have corroboration, one has mismatched measurements and one
has a late reading. The separate key lists the expected component or null
when a primary should be withheld. These synthetic checks do not replace
an independently authored blind evaluation.

Review model_classification separately from decision. For a verified primary,
check the component, primary_root_cause, evidence_ids and ordered causal_chain.
An explicit supported vote nominates a cause only when unique. Counterevidence
checks retain the original open vote in the trace. The publication threshold
remains 70. Score is evidence coverage, not probability.

## Usage declaration

The 14-case deterministic run used 123 evidence calls, zero model calls,
zero tokens and no external services. Its manifest totals the agent's elapsed
time across cases, excluding export and serving. Recalculate from each run's
manifest. The time and generated IDs vary.

An earlier, pre-repair local Ollama smoke test used synthetic schema evidence.

```sh
.venv/bin/python demo_level01.py --scenario schema --agent langgraph --model qwen2.5:7b --allow-fallback
```

| Field | Observed |
| --- | --- |
| Model | qwen2.5:7b, local ID 845dbda0ea48 |
| Configuration | Seed 42, temperature 0, LangGraph 1.3.5, langchain-openai 1.8.11 |
| Execution | langgraph_llm, 2 rounds, 4 model calls, 12 evidence calls |
| Tokens | 10,515 input and 1,177 output |
| Agent elapsed time | 45.271 seconds |
| Result | Real incident, high severity, low confidence, 60/100 below the 70 threshold |
| Review | Tentative schema mismatch. Verified cause withheld. No fallback or external service used. |

This single run verifies the model path. It cannot establish model accuracy.
Use the mode in each usage file to identify fallback. The score is a heuristic.
The test did not measure peak memory or CPU. Prompt and playbook digests
appear in the model usage file.

## Dashboard contract

The monitor reads the latest completed batch and its matching published
investigation from the default reports directory. Saving a report publishes
an atomic reference under `reports/.monitor` keyed by the canonical bundle
location and hashes of allowlisted files. Changing the inputs invalidates
the match. The dashboard checks the review digest and regenerates HTML
from JSON. Superseded links return 404. The monitor exposes no report
directory browser or write action. Keep the reports directory trusted and
the input snapshots immutable. Digests detect changes but do not authenticate
a hostile writer with access to both the report and index.

For a pending batch run `python investigate.py --latest`. For continuous
monitoring start `python investigate.py --watch` after the runtime exists.
The dashboard displays the last published review for the current batch.
It does not stream partial model reasoning. Custom output paths, bundles
without monitor files and reports beyond the 1 MB reader limit use their
offline reviews. For arbitrary normalized input use
`python investigate.py --bundle PATH` and open the printed review.

## Submission handoff

| Owner | Evidence to review before submission |
| --- | --- |
| Member 1 | Verify causal claims, counterevidence and confidence thresholds in representative packages. |
| Member 2 | Confirm the supported fields and nine domain mappings against [the evidence guide](MEMBER_2.md). |
| Member 3 | Record the final approved model build, prompts, resource measurements, reruns and any fallback in the usage declaration. |
| Member 4 | Record the tested Git revision, rerun verification, extract the practice archive, check citations and rehearse the walkthrough. |

Include [setup instructions](../README.md), [design](../DESIGN.md), source,
test log, approved usage declaration and reviewed per-incident exports.
The practice ZIP contains an index, a usage manifest and four files per
case. Keep actual model and organizer-provided evaluation packages separate.
Generate the latter when supplied. Check the four-page design limit in the
final submission format and confirm licensing and contributor credits.
Exclude credentials, virtual environments, raw runtime data and private
logs. This submission covers Level 01 diagnosis only.
