# Stage 3 prompt experiments

All calls use the Stage 1 local ModelClient and unchanged local JSON schemas.
The CLI temporarily binds prompt constants within its own process because
the client chooses the schema by comparing the prompt with DIAGNOSIS_PROMPT.
Run as a standalone CLI, never inside a live graph or threaded server.
No verifier scoring or evidence collection runs in this harness.

## Reproduce

Use the project Python environment and an idle local Ollama server with
qwen2.5:7b and qwen2.5:3b installed. From the repository root in PowerShell,
run one command at a time. Use fresh output directories.

```powershell
python -m unittest discover -s tests
python -m unittest benchmarks.test_benchmark benchmarks.stage3.test_stage3
python -m benchmarks.stage3.run benchmarks/stage3/dev
python -m benchmarks.stage3.report benchmarks/stage3/dev --reference benchmarks/reference.json
python -m benchmarks.stage3.iterate benchmarks/stage3/dev benchmarks/stage3/v2
python -m benchmarks.stage3.report benchmarks/stage3/v2 --reference benchmarks/reference.json
```

The first run pairs frozen [original prompts](original.json) with
[v1](prompts.py). Each model sees identical synthetic records, shared
alternatives, sampling settings, schema, output cap and timeout. Prompt
length varies. 7B runs first. The order of original and v1 alternates by
case. The follow-up runs [v2](refined.py) on the saved payloads after v1
and reuses original rows with reused_baseline=true. Do not count those rows
as additional inference. Elapsed times can vary with order, cache, loading
and CPU contention. The report validates prompt hashes, payloads against
recorded request hashes, local settings and complete model/version pairs.

## Held-out evaluation

Freeze the candidate before an independent author supplies fresh synthetic
cases. Keep the answer key with the author until responses have been
collected. Use a distinct output directory. For a new paired evaluation
of the original and v2, run the following commands separately.

```powershell
python -m benchmarks.stage3.run benchmarks/stage3/blind-01 --refined --cases C:/fixtures/cases.json
python -m benchmarks.stage3.report benchmarks/stage3/blind-01 --reference C:/fixtures/reference.json
```

Use the [development cases](../cases.json) only as a file format example.
Each case key maps to initial and additional lists of [source, observation]
strings and a panel of two to four provisional alternatives. Put the alert
first. E-1 onward are assigned by record order. H1 onward follow panel order.
Keep all records synthetic, neutral and free of identifiers or secrets.
Never embed expected labels, correctness hints or judgments in observations.
The model receives neither case keys nor reference files. The runner does
not import the grader. The answer key uses the same case keys with statuses,
selected (an ID or JSON null), decision, optional failure_domain and anchors
(mapping supported IDs to lists of relevant evidence IDs). Include cases
with genuinely conflicting observations, independent faults, legitimate
false alarms and coverage of all nine domains. Keep ambiguous cases explicit
in the reviewer rubric. Do not retune after seeing held-out results.

Review saved sanitized text against the evidence. Use the [worksheet](../review.csv)
with one row per model, prompt and case. Blind reviewers to model and prompt
labels where possible. Record whether a proposed mechanism is qualified,
what would distinguish it, and whether each claimed fact is entailed by its
citations. A displayed count alone cannot establish its causal mechanism.
Record omissions and invented events separately. The automatic status
check is exact matching. It cannot adjudicate reasonable alternate readings.
The revision stage tests a fixed panel, not correction of the model's own
initial output.

## Coordination with the graph and contract owners

- The current schema types IDs, status, domain, decision and component as
  strings without constraining them to valid values. Consider dynamic ID
  enums, coverage checks and application validation before scoring.
- A single selected ID, component and domain cannot encode multiple proven
  faults. JSON null and unknown can signal ambiguity but cannot distinguish
  competing alternatives from coexisting faults. The current verifier caps
  confidence for multiple supported hypotheses. Agree on representation
  and scoring before adopting a multi-fault policy.
- Assumptions and discriminating checks share the statement field. There
  is no structured contradiction, uncertainty or claim-to-observation
  relation beyond citation lists. A visible ID only establishes existence.
- A real incident may have an unknown cause. Keep incident decision,
  mechanism and cause selection separate in downstream evaluation.
- The production graph constructs its own candidates and may fetch more
  evidence. This controlled panel cannot predict end-to-end scores.
  Neither development prompt is activated in production.

## Focused follow-up and combined table

The [focused verifier](focused.py) keeps the original structure, removes
ambiguous selection placeholders and adds mechanism and evidence guidance.
The follow-up calls 7B only on the saved revision payloads. It does not
repeat the initial phase. The combined table counts each original trial
once. For reproduction, use a fresh root with the same subdirectory names
(dev for replay, v2 for replay-v2, v3 for the focused run).

```powershell
python -m benchmarks.stage3.focused benchmarks/stage3/dev benchmarks/stage3/v3
python -m benchmarks.stage3.summary benchmarks/stage3 --reference benchmarks/reference.json
```

The second command generates a local table from dev, v2 and v3.
