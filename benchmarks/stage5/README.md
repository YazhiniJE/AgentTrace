# Stage 5 experiment

[Findings](findings.md) |
[Member 1 proposal](MEMBER1.md) | [Deadline investigation](TIMING.md)

This is a standalone benchmark. It uses the Stage 3 process-local prompt
binder and Stage 4 contracts. No production imports point into Stage 5.
Use a separate process and an idle local Ollama server with qwen2.5:7b.

From the repository root in PowerShell with the existing AI environment:

```powershell
python -m benchmarks.stage5.run benchmarks/stage5/replay
python -m benchmarks.stage5.report benchmarks/stage5/replay --reference benchmarks/stage5/reference.json
python -m unittest benchmarks.stage5.test_stage5
python -m unittest benchmarks.test_benchmark benchmarks.stage3.test_stage3 benchmarks.stage4.test_stage4
python -m unittest discover -s tests
python -m benchmarks.stage5.timing_probe --count 20
```

For live runs first generate the local Stage 4 baseline under
`benchmarks/stage4/dev` as shown in the [handoff](../../MEMBER3_HANDOFF.md#optional-live-runs).
The offline tests do not need this baseline.

## Design

- P and Q use the saved Stage 4 first two calls from each prompt. Frozen
  calls three and four supply the baseline. The experimental arm calls the
  model twice with the same evidence and its matching unchanged verifier.
- R is a new retention control. The Stage 4 trajectory is run once per
  prompt. The experiment branches after its second call. A paired comparison
  costs six total calls per control prompt, four in each logical trajectory
  with two shared. Each real call uses the inherited 300 second client cap.
- Regeneration uses the same evidence-only prompt for both versions,
  temperature zero, seed 42, the same response schema and 1800 output cap.
  It sees all updated records in order and no previous ideas or statuses.
  Matching inputs are repeated, so observed differences can include
  backend variation. Calls are sequential and requests never execute.
- Only explicit mechanism proposals citing a newly disclosed ID may enter
  the verifier. The merge retains existing candidates, uses free slots
  first, then slots whose previous assessment was weakened with a new
  citation. It never promotes a proposal to supported. All merged entries
  start open. A proposal already covered by one supported assessment's
  citation set is skipped. Exact statement duplicates are skipped. All
  decisions are logged. Citation overlap is an imperfect proxy for
  coverage. The model's Observed label is a proposal, never trusted proof.
- An invalid regeneration is logged and blocked from verification. Invalid
  verifier output stays in the report as a failure, with no repair or retry.
  Model errors stop the run. IDs are scoped to a single panel. New slot
  assignments are recorded separately from the original response. No
  evidence reference is remapped.
- The grader alone loads the answer key. It verifies the saved baseline
  transitions and replays the branch and request hashes without inference.
  The measurements compare calls three and four only. Timing comparisons
  include cold starts and caching, and P and Q baseline timings come from
  a different session. The raw transcripts, actual inputs, merge logs and
  usage are in dev/responses.jsonl. Review semantic findings separately
  from automated field and contract matches.
