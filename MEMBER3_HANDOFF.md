# Member 3 handoff

Branch `member3-llm-integration`. The reliability implementation and benchmark tools are packaged with
synthetic offline fixtures.

## Production behavior

- `agent/cli.py` supplies shared flags to both CLIs. `investigate.py` uses
  the same validation. The LangGraph defaults are 180 seconds per call
  and 600 seconds overall. Each flag accepts 1 to 900 seconds. The
  deterministic default remains 60 seconds. Fallback requires explicit
  opt-in.
- `agent/llm_graph.py` uses the existing prompts and local ChatOpenAI
  transport with per-stage JSON schemas, compact payloads, no SDK retries
  and at most four calls. Loopback, proxy and redirect controls remain.
  The external opt-in, collection rules, routing and verifier scoring
  are unchanged.
- A retained evidence payload exceeding the 45,000-character record
  budget fails explicitly. Local calls check Ollama's active window via
  /api/ps after inference. Unknown token counts or window, a full window
  and generation length stops are errors. These checks cannot detect
  every possible server-side omission. Inspect usage.inference for time,
  tokens, context and format validity. Schema validity cannot prove support.
- Errors distinguish investigation deadline, request timeout, connection,
  API, context, generation limit, invalid JSON and invalid response.
  Diagnostics omit prompts, evidence and raw provider messages.
- Stage 6 fixes the [Windows timing race](benchmarks/stage5/TIMING.md).
  The client charges setup against both budgets and uses the earlier
  absolute end time. Ties favor the investigation. When its own deadline
  scope expires, the client latches exhaustion even if the monotonic clock
  is one tick early. Later calls cannot start. Earlier provider and shorter
  request timeouts leave the remaining investigation budget intact.
  Tests freeze the client clock and trigger actual next-loop cancellation.
  The 50 ms probe uses mocked I/O. Before the fix it produced 12 deadline
  and 8 timeout diagnoses. Afterward it produced 20 deadline diagnoses.
  The historical timing file remains unchanged.

## Recommended local setup

Use Windows Python 3.12 with requirements-ai.txt installed and an approved
local Ollama server. Prefer the installed qwen2.5:7b for further evaluation
with the original production prompts. Use qwen2.5:3b for faster transport
checks. Keep temperature 0, seed 42 and 1,800 output tokens. The recorded
development runs used 4,096 active context tokens on CPU. Check actual
usage on new incident sizes and increase server context if necessary.
Keep the default bounded budgets and disable fallback for evaluation.
This recommendation does not establish production readiness.

## Evidence and open limitations

All reported model results predate Stage 6. Stage 6 ran offline regression
tests and the timing probe only. Each benchmark used synthetic incidents.
The same cases were reused for tuning. Semantic reviews were assistant
judgments and still require independent human review.

| Stage | Main result | Remaining limitation |
|---|---|---|
| 1 | Original 30 s cap reproduced. Real 3B graph completed four calls, 8,743 input and 1,405 output tokens in 236.11 s. | Confidence was 0/100. Time included queueing. |
| [2](benchmarks/README.md) | 7B vs 3B matched 8/9 vs 3/9 statuses and 4/4 vs 2/4 decisions. Median calls took 25.74 vs 12.96 s. | Fixed shared hypotheses cannot measure self-revision. |
| [3](benchmarks/stage3/findings.md) | V2 on 7B raised status matches from 8/9 to 9/9. Decisions fell from 4/4 to 3/4. | V1 confused IDs. V2 still made unsupported claims. The focused follow-up also regressed. |
| [4](benchmarks/stage4/findings.md) | All 16 autonomous outputs passed proposed checks. Both versions missed a newly revealed access failure. | All 14 initial statements survived verbatim. The offline validator rejected 21 of 68 previous responses. |
| [5](benchmarks/stage5/findings.md) | Independent regeneration recovered the missing permission in both branches. Mechanism matches rose from 1/4 to 3/4. | Only 2/4 had both correct mechanism and valid contract. Decision accuracy stayed 3/6 and correct abstention 1/2. One control lacked a correct initial candidate. |

Stage 5 compared calls three and four only. The paired baseline took 464.35 s
and the experiment 436.08 s across six branches. Earlier-session baseline
timing and cache effects preclude a general speed claim. The two successful
discoveries used the same incident. Do not count them as independent cases.

## Member 1 decisions before integration

Keep [contract validation](benchmarks/stage4/MEMBER1_APPROVAL.md) experimental.
Approve status and decision enums, nine domain IDs plus unknown, 2 to 4
unique H1 through H4 candidates, complete assessments, request-specific
visible evidence IDs, citation requirements and a single uniquely supported
selection or JSON null. Decide how to handle invalid outputs within budget.
Do not repair invented references or choices. Agree on multi-fault reporting,
abstention rationale, candidate lineage, tool argument checks and human
review of semantic support. Measure dynamic schema support before rollout.

### Proposed Stage 5 integration

1. Behind a disabled flag, capture the first visible evidence IDs and keep
   previous candidates and assessments on the existing retry route.
2. In the existing second diagnosis call, supply the full updated evidence
   with empty candidate and assessment arrays. Explicitly select the
   diagnosis schema independently of prompt text. Never use the benchmark's
   temporary process-wide prompt bindings in a live server.
3. Validate the response before merging. Review [method.py](benchmarks/stage5/method.py)
   for the experimental gate. It considers explicit mechanisms citing new
   evidence, skips duplicates and protects supported and open candidates.
   Use free slots first, then a weakened slot with new counterevidence.
   Record displacement and round-specific IDs. A prefix or shared citation
   alone cannot prove entailment or redundancy. The gate missed a correct
   control explanation citing only old records.
4. Send the merged panel as open candidates to the unchanged final verifier.
   Validate selection, domain, decision and citations before scoring.
   Preserve the deadline, four-call cap and retrieval limits. No extra
   fallback or silent correction. See [integration notes](benchmarks/stage5/MEMBER1.md).
5. Production may stop before retry. Test the real route separately after
   approval. The benchmark forced regeneration and did not exercise routing.

## Reproduction

Stage 6 passed all 57 project tests and 20 benchmark tests on the first
full run. The project suite took 26.254 s and the benchmark tests 0.151 s.
The Git whitespace check passed.

### Clean checkout with Python 3.12

From the repository root in PowerShell, install the AI dependencies so all
77 tests run without skips. After installation the two suites use local
fixtures and mocked inference. No credentials, Ollama, saved runs or model
downloads are needed. The dashboard tests use a loopback HTTP server.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-ai.txt
python -m unittest discover -s tests
python -m unittest benchmarks.test_benchmark benchmarks.stage3.test_stage3 benchmarks.stage4.test_stage4 benchmarks.stage5.test_stage5
```

The optional diagnostic `python -m benchmarks.stage5.timing_probe --count 20`
uses mocked I/O with real clocks. It is separate from the 77 tests.

### Optional live runs

For future authorized local reproductions, use an idle server, run sequentially
in a fresh checkout with no prior outputs. These commands perform real
inference. Each runner refuses to overwrite an existing run directory.

```powershell
ollama list
ollama ps
python demo_level01.py --scenario schema --agent langgraph --provider local --model qwen2.5:7b --request-timeout 180 --seconds 600
python -m benchmarks.run benchmarks/results
python -m benchmarks.report benchmarks/results
python -m benchmarks.stage3.run benchmarks/stage3/dev
python -m benchmarks.stage3.report benchmarks/stage3/dev --reference benchmarks/reference.json
python -m benchmarks.stage3.iterate benchmarks/stage3/dev benchmarks/stage3/v2
python -m benchmarks.stage3.report benchmarks/stage3/v2 --reference benchmarks/reference.json
python -m benchmarks.stage3.focused benchmarks/stage3/dev benchmarks/stage3/v3
python -m benchmarks.stage3.summary benchmarks/stage3 --reference benchmarks/reference.json
python -m benchmarks.stage4.run benchmarks/stage4/dev
python -m benchmarks.stage4.report benchmarks/stage4/dev --reference benchmarks/stage4/reference.json
python -m benchmarks.stage5.run benchmarks/stage5/dev
python -m benchmarks.stage5.report benchmarks/stage5/dev --reference benchmarks/stage5/reference.json
```

Substitute qwen2.5:3b for the original Stage 1 demo. The Stage 5 runner
reads the local Stage 4 dev run. The Stage 4 report uses the Stage 2 and
Stage 3 runs generated above. Fresh generations may differ from the
historical measurements. No transcripts are distributed with the tests.

## Independent evaluation still required

Freeze prompts and thresholds before receiving unseen synthetic inputs.
Use [the held-out protocol](benchmarks/stage3/README.md) and separate keys.
Have independent authors cover all nine domains, false alarms, absent and
contradictory evidence, simultaneous faults, full panels, shared citations
and controls with a genuinely correct initial candidate. Blind reviewers to
model and prompt where practical. Compare claim-level relevance, inventions,
necessary replacements, wrongful displacement, correct abstention, coverage,
contract rejection and latency across repeated, counterbalanced trials.
Keep failed trajectories in the denominator. Separate initial-generation
errors from revision errors and final verifier errors.

## Git and data review

The offline fixtures are in [benchmarks/fixtures](benchmarks/fixtures).
The Stage 2 manifest freezes the prompt and synthetic input digests. The
Stage 5 test uses a small authored response pair with the Stage 4 synthetic
observations. No tests read inference output directories.

Keep virtual environments, caches, runtime data, reports, credentials,
private inputs, unseen keys and generated transcripts out of Git. Existing
local runs are preserved and ignored. Only synthetic development cases and
their offline reference keys are included. Store new runs under the ignored
paths above and review the staged file list before sharing.
