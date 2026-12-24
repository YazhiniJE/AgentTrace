# Stage 4 autonomous hypothesis revision

Run from the repository root in PowerShell with the project AI environment
and an idle local Ollama server with qwen2.5:7b installed.

```powershell
python -m benchmarks.stage4.run benchmarks/stage4/replay
python -m benchmarks.stage4.report benchmarks/stage4/replay --reference benchmarks/stage4/reference.json
python -m unittest benchmarks.stage4.test_stage4
python -m unittest benchmarks.test_benchmark benchmarks.stage3.test_stage3
python -m unittest discover -s tests
```

The report requires local Stage 2 and 3 runs. Follow the
[full sequence](../../MEMBER3_HANDOFF.md#optional-live-runs) in a fresh checkout.
See [semantic review](findings.md) and
[questions for Member 1](MEMBER1_APPROVAL.md).

## Design

Two synthetic development cases have two batches of observations each.
The runner accepts --cases pointing to independently authored synthetic
fixtures with the same structure. Use neutral case keys and [source,
observation] pairs in each batch. Only the first record is the selected
signal. The offline answer key has separate decision, domain and review
fields. No predefined hypotheses or reference labels enter inference.

The runner uses the isolated Stage 3 prompt binder with the original and
V2 system prompts and unchanged production response shapes. Run this as a
standalone process. Both versions see identical external evidence in the
same order. Their own prior outputs intentionally differ. The prompt order
alternates by case. Each call uses a fresh local client, temperature zero,
seed 42, 1800 output token limit and 300 second deadline. A timeout stops
the run. No requests overlap.

1. Generate hypotheses from batch one. Save statements, citations and tool
   requests. No tools are executed. Evidence release is independent of
   requests so both prompts see the same observations.
2. Reassess those hypotheses with both batches.
3. Regenerate hypotheses with both batches, the original candidates and
   their assessments. The model can replace or add ideas. There are no
   prompt additions forcing revision.
4. Verify the newly generated set with both batches. Do not carry old
   statuses forward under potentially reused IDs.

The experiment retains all IDs and citations exactly as emitted. Hypothesis
statements are mapped to the graph's candidate field and initialized open.
The original sanitized text is saved alongside every payload in
dev/responses.jsonl. A transport error, redaction, invalid JSON, shape
failure or empty generation stops that trajectory. Otherwise even an
invalid reference can be carried as untrusted data for observation.
Stricter validation is offline and never rewrites an output.

## Interpretation

The grader checks request hashes and replays the transition sequence. The
production shape is checked with the existing benchmark schema checker.
The proposed enum and request-specific ID rules run on the same saved
text. The final check adds uniqueness, coverage, citation and selection
consistency. See dev/checks.json for per-call issues, latency, tokens and
requests. Review semantic changes by statement content across rounds.
A valid ID can cite irrelevant evidence. Neither model grades itself.
This small batch is exploratory. Timing includes local load and caching.
