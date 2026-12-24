# Controlled local LLM benchmark

For the [77 offline tests](../MEMBER3_HANDOFF.md#clean-checkout-with-python-312)
use the source and packaged fixtures. The following live workflow is optional.

From the repository root in PowerShell, use Python 3.12 with the project's
AI dependencies installed. Start with an idle local Ollama server and both
tags already installed. Avoid other inference during the run.

```powershell
ollama list
ollama ps
python -m unittest discover -s tests
python -m unittest benchmarks.test_benchmark
python -m benchmarks.run benchmarks/run-02
python -m benchmarks.report benchmarks/run-02
Get-Content benchmarks/run-02/comparison.md
```

Use a new output directory on every run. The runner refuses to overwrite an
existing directory. Regenerate a report from a local run using the same
output directory as the report argument.
The reference labels and report are local files. No grading request is sent
to either model.

## What is controlled

- Four synthetic cases in `cases.json` contain only observations and
  provisional alternatives. The runner never reads `reference.json`.
  Only the payload in each input triple is sent with the stage prompt.
  Case keys and phase labels stay local.
- Each model sees the same ordered sequence A through D. Each case begins
  with the project's diagnosis prompt and two records. The second call uses
  the verifier prompt with the original records, additional observations and
  the same candidate list for both models. Every candidate starts open.
  This measures updating a common set of hypotheses. It does not measure
  self-correction of each model's own generated text. Initial IDs are local
  to that call. Compare ideas by meaning across phases.
- The harness calls the existing local ModelClient and Ollama JSON Schema
  contracts directly. No graph scoring, tools, retries or fallback run.
  Requests for tools are recorded and never executed. The two model tags
  are fixed in code, 3B first and 7B second. Each call has a fresh client,
  temperature 0, seed 42, 1,800 output token cap and 300-second deadline.
  Inference is sequential. A timeout stops the run to avoid contention.
  Other call failures appear in the JSONL. A partial run cannot be graded
  as complete.
- `inputs.json` contains the synthetic payloads. `responses.jsonl` stores
  one row per call with sanitized model text, errors, identity, timing,
  active context, token counts and a hash of the prompt, payload and schema.
  Sanitization applies project secret, key, phone and email patterns without
  shortening long strings. Treat output as untrusted text. Use only synthetic
  observations. `elapsed` includes setup and cleanup. The call duration in
  `usage.inference` includes the Ollama context query.
- The offline report checks hashes, completeness and shared settings.
  `scores.json` follows the input order per model. `comparison.md` compares
  JSON syntax, schema, selected ID, status matches, decision and citations.
  Invalid or missing assessments receive no status credit. A key record
  hit requires a supported assessment with a listed anchor. References
  count occurrences, including repeats. A gap means no visible ID for a
  causal step or supported/weakened assessment. Open hypotheses may lack
  citations. Domain scoring excludes D because it spans two domains.
  Check model identity, errors and active windows before comparing results.

## Independent human review

Use `review.csv` as a blank worksheet. Read the sanitized responses and
inputs alongside `reference.json`. For each case and model record the
following judgments with evidence IDs and brief reasoning.

1. Initial coverage. Are the hypotheses distinct and plausible given only
   the first two records? Mark speculation separately from factual claims.
2. Semantic correctness. Does the final explanation identify the observed
   mechanism and distinguish it from symptoms or unknown upstream causes?
3. Support. Check each assertion against its citations. Flag inventions,
   contradictions and relevant records omitted from the reasoning.
4. Abstention. Check whether both the selected ID and prose avoid an
   unjustified unique cause. Distinguish insufficient observations in C
   from two confirmed faults in D.
5. Revision. Compare the initial ideas with the later explanation. Check
   whether the shared alternatives were reconsidered using the new records.

Use pass, partial or fail for each judgment and document disagreements.
Neither schema validity nor a visible citation establishes truth.
One sample per case and model is exploratory. Timing includes cold loads
and cache effects. Do not infer a general quality ranking from four cases.
