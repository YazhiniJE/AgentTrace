# Member 1 repair review

24 December 2026 | Level 1 | fix/member1-verifier | base 4bf30d1

**Current verdict: ready for integration review, blocked for autonomous RCA submission.** The follow-up restored the genuine source-decline explanation. The live contract mismatch still produced no verified cause. The final five-case results and test counts at the end supersede the first repair results.

## Reproduction before production edits

I compared origin/level01-incident-agent to its merge base with origin/main. The unfinished branch changed only agent/llm_graph.py. Its token overlap flag did not change the score. Its first supported candidate supplied primary text and citations independently of the selected ID. I did not merge it.

* D1 reproduced at 90/100 using the audit meteor claim, duplicated steps and real config, run and metrics IDs. With a valid H1/H2 panel, a reversed field assertion, contradictory step, duplicate step, duplicate assessment, unrelated citation and fabricated candidate each scored 90 too. An invented selection already abstained. The new primary field was absent.
* D4 was partly historical. The existing replay regression passed on main. A 1990 change gave medium confidence and contradictory delivery gave low confidence with a delivery conflict. Duplicating a CSV row on the schema run already gave low confidence and evidence gaps. The new regression initially failed on the absent primary field. These controls remain in place.

## Evidence and decisions

- agent/grounding.py parses whole assertions in a conservative vocabulary. It checks citations against the visible set and compares typed source, contract, manifest, run, log and metric observations. A measurement can use the form **COMPONENT ATTRIBUTE=ACTUAL expected EXPECTED** with the corresponding independent failure records. Arbitrary component and attribute identifiers are data. Free-form explanations outside supported predicates remain unverified.
- A citation alone gives no points. The verifier checks the candidate, decision, domain, first affected component, root and ordered mechanism, outcome and optional signal separately. Each step has its own records. A failed step and a later skip are observations. Causal attribution remains an inference. A possible rename requires one missing and one added column plus a relevant change. This still cannot prove a rename mapping.
- The score is a coverage heuristic. A checked temporal association scores 50, a corroborated mechanism 75 and the strongest comparisons 90. An untested competitor caps the score at 65. Missing checks or open alternatives cap it at 80. Conflicts and detector disagreements cap it at 60. Scores below 70 cannot publish a verified primary or its citations. The independent classifier still supplies the incident decision. Model classification remains separately visible.
- agent/workflow.py and agent/conflicts.py narrow change provenance, detect disagreement in observed input columns and counts and require healthy execution steps for a technical false alarm. Multiple supported findings preclude a unique primary. Report additions include independent_faults, cascading_failures, contributing_factors, competing_explanations and unresolved_hypotheses. Separate failed branches require individual evidence. Missing edges cannot exclude a common upstream cause. Downstream skips and possible contributions are labeled as inferences. A typed mismatch preceding failure does not establish the causal mechanism.
- The graph preserves scoped read-only tools, deadlines, redaction, progress events and the four-call ceiling. No new evidence sources, writes to incident bundles or Level 2 actions were added.

## Member 3 research

Stage 4 validation now checks distinct candidate IDs, response coverage, visible unique references, statuses, domain, decision and sole supported selection or JSON null. Duplicate JSON keys are rejected. A bad panel or assessment cannot authorize a diagnosis. Existing transport failures remain explicit. The implementation retains ruled_out for checked contradictions and compatibility with reason-less scripted assessments. It does not impose experimental dynamic decoding enums or reject unused top-level metadata.

On a low-score retry, call three receives current evidence without earlier candidates or assessments. Stage is explicit. Reconciliation retains prior alternatives, admits new statements in free slots and permits replacement only after a checked refutation. It records proposal, round, new evidence IDs, admission and displacement. Call four reviews the panel from scratch. The benchmark prefix test, shared-ID heuristic, forced retry and global prompt changes were excluded. A full panel of plausible candidates can still prevent admission. Equivalent paraphrases can use more than one slot. Raw responses are not persisted.

## Reproduction commands

Run from the repository root with the AI environment activated.

```powershell
python -m unittest discover -s tests
python -m unittest benchmarks.test_benchmark benchmarks.stage3.test_stage3 benchmarks.stage4.test_stage4 benchmarks.stage5.test_stage5
python -m benchmarks.member1_live
git diff --check
```

The live command uses temporary synthetic bundles and the actual local model with fallback disabled. It emits sanitized report summaries. Human evaluation compares the checked cause and classification to the independently generated case facts. Successful JSON is only a transport check.

## First repair regression results

- Project discovery ran 102 tests in 89.767 seconds. 101 passed, including all nine new tests. One error occurred in test_integration.Integration.test_tamper_and_link_rejected. Its tampered-content check ran, then Windows denied creation of the temporary symbolic link with WinError 1314. A separate run outside the sandbox had the same result. The final dashboard rejection of that physical link remains unverified. No existing tests were edited or skipped.
- All 20 benchmark tests passed in 0.161 seconds. The whitespace check passed.
- The retry regression removes the correct explanation from the initial candidate set. Updated change evidence reaches call three without the old prompts. The new H3 is selected on call four and the diagnosis cites its own assessment. The reordered positive control selects H1 even when it appears last.
- Additional controls cover an unknown component with a typed deviation, parallel branches, propagation, conflicting schema observations, a healthy reconciliation, a skipped step, incomplete evidence, fabricated text using valid IDs, repeated steps, missing coverage, invalid selection and inverted facts.

## First repair local inference on 24 December

Ollama returned qwen2.5:7b from the local 4.7 GB model, ID 845dbda0ea48. CPU, active context 4,096 tokens, temperature 0, seed 42. No external services, injected models or deterministic fallback. Token counts sum the provider metadata across calls. Durations are wall seconds per investigation and include contention from concurrent regression runs. Each row is one trajectory. The first four ran in one process during development before final conflict, validation and summary hardening. The last case ran separately after those changes, before a final wording change to multi-fault justifications, with `python -m benchmarks.member1_live --case contradiction`. These are exploratory observations, not a held-out accuracy estimate.

| Case | Expected decision | Model decision | Application decision | Primary score | Calls | Input | Output | Seconds |
|---|---|---|---|---:|---:|---:|---:|---:|
| Reconciled source decline | False alarm | Incident | False alarm | 0 | 4 | 3604 | 935 | 166.407 |
| Incomplete telemetry | Insufficient | Incident | Insufficient | 0 | 4 | 3544 | 989 | 143.718 |
| Concurrent branches | Incident | Incident | Incident | 0 | 4 | 4607 | 1378 | 198.297 |
| Contract mismatch | Incident | Incident | Incident | 0 | 4 | 8710 | 1023 | 249.688 |
| Contradictory telemetry | Incident | Incident | Incident | 0 | 4 | 4152 | 1060 | 175.547 |

## First repair interpretation

- All 20 calls produced JSON. The model classified every case as a real incident, correct on 3/5. The independent application decision was correct on 5/5. At 24,617 input and 5,385 output tokens, total investigation time was 933.657 seconds, averaging 186.731 seconds per case.
- Verified primary coverage was 0/5. All five diagnoses abstained with low confidence. Abstention was warranted for incomplete, concurrent and contradictory evidence. The system missed both a verifiable source reconciliation and a unique schema explanation, scoring 0/2 on those positive controls. Counting correct abstentions as well as correct explanations gives 3/5 appropriate root decisions. No verified false cause escaped, but precision among verified causes is undefined.
- Qwen proposed the correct missing field on the schema case. The final assessment cited the failure log and configuration without the delivered file, and the verification contract also failed. A short-delivery alternative contradicted the row counts. The concurrent run mentioned memory kills, omitted the invalid session mechanism and invented a dependency between sibling branches. On the false alarm it proposed unprocessed records despite matching counts. The incomplete run asserted failure without a failed step. The contradictory run suggested missing weather data without establishing it. Thus 5/5 candidate sets included at least one unsupported or contradicted proposition. Candidates are provisional. A raw selected-cause hallucination rate cannot be recovered from these sanitized summaries.
- These results do not establish reliable autonomous RCA. The narrow grammar can reject truthful paraphrases. A valid temporal relation cannot by itself prove causation. A scoped source and manifest can share an upstream error. Independent review on unseen incidents and more positive live controls are needed before using confidence as a release criterion.

## Follow-up investigation of the two missed positives

The original temporary JSONL summaries retained final reviewed hypotheses, their references, classification, gaps, timing and generation traces. The old process discarded raw completions and temporary bundles. I inspected the surviving summaries and regenerated both payloads with the same producers, selection and tool calls. Batch identifiers and times differ. A generic contract flag in the historical run cannot establish which exact raw field failed. Later trace records capture model test bindings and selection before verification, plus checked assessments, specific contract errors and gaps. No raw provider transcript is written to the incident report.

### Historical rejection analysis

All required primary records were retrieved before verification. The first read-only log query includes run steps and the metrics tool supplies source, manifest, metrics and observations. Contract history can still be retrieved in a later tool call.

| Control and candidate | Evidence and rejection |
|---|---|
| Decline H1, ledger lost records | Cited run alone. The steps succeeded and delivered, manifest and published counts were all three. A failed ledger was an incorrect hypothesis. The old grammar also failed to parse this paraphrase. |
| Decline H2, incomplete or delayed delivery | Source, manifest and alert supplied. Equal counts contradict incompleteness. Those records cannot prove delivery delay. The compound explanation remained open. |
| Decline H3, constraint violation prevented processing | Source and manifest supplied. Constraints were unevaluated, no violation was established and full processing succeeded. The model left it open. |
| Decline, missing positive | No candidate explained the matching source and fresh published value of 75 versus previous 250. The model classified an incident, disagreeing with independent technical false alarm classification. No eligible mechanism reached the scorer. |
| Contract H1, transformation failed on missing unit_price | Correct factual mechanism proposed. Only the failed log and configuration were cited. The retrieved source and run were missing from this assessment. The original grammar independently rejected the equivalent sentence even with complete references, reproduced in a new regression. |
| Contract H2, ingestion delivered too few rows | Metrics and manifest contradicted this claim, with ten expected and ten delivered. |
| Contract H3, freshness alert on batch mismatch | Alert and alert log describe an effect, without explaining the cause. |
| Contract H4, warehouse skipped after transformation failure | Run and skip log establish the statuses. The dependency relation is relevant to propagation. The skip is not the originating fault. The old model reason incorrectly denied evidence of the earlier failure. |
| Contract, final selection | Model and detector agreed on incident. The final verification contract also failed. The original combined coverage, citation or selection error cannot be narrowed retrospectively. |

Neither positive failed because the score was slightly below 70. They reached zero before the positive coverage score could be applied. Adding tool calls or lowering the threshold would not solve those errors.

### Changes in this pass

- Added tests for the actual component and missing-column paraphrase, wrong component, wrong field, a complete reconciliation, cross-bound comparison and invented comparison. Both positive regressions failed before implementation.
- When all input, manifest, execution and metric records are present, the local model may reference a typed comparison. Each test names a relation, operands, two ordered claims and scoped record IDs. Availability depends on data types. No test is selected based on the observed result. The model proposes alternatives, independently judges each, selects an ID and component and classifies the incident. The application checks the bound relation, component, citations and outcome. Arbitrary new explanations remain possible via the other option. Unstructured bundles continue to use the open proposal contract.
- Model-chosen comparisons resolve to their declared citations only. A missing or mismatched test, an invented citation or a supplied replacement root cannot silently inherit a known result. Free-text responses retain their original citation requirements. The parser recognizes variants of missing-column claims by extracting the component and field and checking both arguments. It does not treat arbitrary similar text as entailed.
- Windows isolation check used CreateSymbolicLinkW with a temporary target independent of the application. Both normal creation and flag 2 returned failure with error 1314. The process token lacks SeCreateSymbolicLinkPrivilege and the Developer Mode setting was absent. No security tests, OS policy, privilege or settings were modified.

### Follow-up development attempts

These runs used real local Qwen 2.5 7B with fallback off. Each completed development trajectory used four calls. They are reported separately from the final five-case evaluation to avoid counting the same fixtures as independent cases.

| Control and iteration | Input tokens | Output tokens | Seconds | Why no primary was published |
|---|---:|---:|---:|---|
| Decline, initial comparison references | 4356 | 1014 | 180.391 | Selected H3 source decline but classified it as an incident. Count mismatch, row loss and missing delivery were left open. Both classification and competitor checks failed. |
| Contract, initial comparison references | Unknown | Unknown | Fourth call timed out at 180.02 | The benchmark retained the error only. A completed verdict cannot be inferred. |
| Decline, paired operands | 3872 | 1009 | 454.657 | H1 source decline and H2 row loss were proposed, but the optional free statement conflicted with the test binding. Both panels were rejected before scoring. The final reviewer selected H2 outside the empty panel. |
| Decline, separate novel proposal | 3848 | 671 | 256.422 | Supported H1 source decline, weakened H2 row loss, selected H1 and named ledger. Incorrect incident classification alone vetoed the otherwise valid selection. |
| Contract, separate novel proposal | 9994 | 682 | 474.515 | Both rounds weakened H1 columns and H2 source decline but selected H1, violating selection consistency. The model also incorrectly classified the failed run as a false alarm. |
| Contract, explicit platform state | 9972 | 761 | 362.563 | Round one correctly selected H1 columns but reported unknown platform health. The verifier incorrectly reopened the weakened H2 source decline despite equal cited source and previous values. Round two selected weakened H1 while marking H2 supported. Selection and classification both failed. |

The last defect had two independent effects. Unknown platform health blocked publication. Even with a correct class, the unrecognized counterevidence would have capped confidence at 65. A failing regression reproduced the second issue with a correct class. The repair checks the actual numeric comparison with both references. For column comparisons the prompt also pairs each declaring stage with its recorded status and declaration ID, regardless of whether the step succeeded. No failed component is selected for the model.

The provider now explicitly judges whether the platform is healthy and reconciled, technically failed, or unknown. These labels map one-to-one to public decisions, independently of the selected cause and detector. The verifier still rejects disagreement. The model may request more tools, but malformed arguments remain blocked. Free-text comparisons additionally cover source decline and a named component losing records. A counterfactual changed the published value from 75 to 74 with identical candidate text and references. Only the matching reconciliation passed.

### Follow-up live evaluation

One final trajectory per case, same local model, fallback disabled. The three telemetry controls use the existing free-text contract. They ran while the typed interface for the two source comparisons was being refined. Measurement checks did not change during those runs. Some requests queued behind other local investigations. Latencies include that wait and are unsuitable for estimating single-user throughput. The two positives are development controls used during tuning, so results do not estimate accuracy on unseen incidents.

| Case | Model classification | Application classification | Primary / score | Calls | Input | Output | Seconds |
|---|---|---|---|---:|---:|---:|---:|
| Decline | False alarm | False alarm | Source decline, 80 | 2 | 1915 | 460 | 146.797 |
| Incomplete | Incident | Insufficient | Abstain, 0 | 4 | 3519 | 958 | 280.688 |
| Concurrent | Incident | Incident | Abstain, 0 | 4 | 4607 | 1378 | 361.750 |
| Contradictory | Incident | Incident | Abstain, 0 | 4 | 4152 | 1069 | 387.078 |
| Contract mismatch | Insufficient | Incident | Abstain, 0 | 4 | 10296 | 841 | 308.672 |

The last schema run completed at 20:53:43 local time. The saved response, four inference timings and final Ollama HTTP 200 agree. The five rows use the last completed result for each case from the local temporary files member1-verified.jsonl (decline), member1-negative.jsonl (all three controls) and member1-contract-final.jsonl (contract). Across 18 real calls the provider reported 24,489 input and 4,706 output tokens. Summed investigation latency was 1,484.985 seconds, averaging 296.997 seconds. This sum includes concurrent wait time. All five runs reported local qwen2.5:7b, no injected model, no external service and no fallback.

| Follow-up metric | Result | Definition |
|---|---:|---|
| Qwen classification accuracy | 3/5 (60%) | Three-way decision before independent triage |
| Application classification accuracy | 5/5 (100%) | Final three-way incident decision |
| Verified explanation accuracy | 1/2 (50%) | Both positive controls, including the benign explanation |
| Technical root cause accuracy | 0/1 (0%) | The contract mismatch was the only positive control with a unique technical fault |
| Correct abstention rate | 3/3 (100%) | Incomplete, concurrent and conflicting evidence |
| Incorrect abstention rate | 1/2 (50%) | Contract mismatch missed out of two answerable cases |
| Unsupported published diagnoses | 0/1 (0%) | One published primary, zero unsupported primaries across five cases |
| Correct explanation or justified abstention | 4/5 (80%) | One correct explanation and three justified abstentions |

### Final decisions and limitations

- Decline. H1 source decline was supported and H2 row loss weakened. Source and report values matched at 75 versus 250 previously. All three input records were reconciled with fresh output. Qwen selected the monitored component and reported healthy operation. Model gap entries named two already visible IDs, which limited the score to 80. Some malformed tool arguments were blocked. The verifier had sufficient independent evidence.
- Incomplete. The model asserted an upstream failure despite an unknown step status. A deviation and downstream symptom did not prove execution failure. No checked predicate established the cause. Independent triage rejected the model's incident classification.
- Concurrent. The failed branches had separate observations. The model's proposed sibling dependency was unsupported, and the downstream skip did not identify a unique primary. The two findings remain separate.
- Contradictory. Simultaneous readings disagreed for the same component and attribute. The failed run established an incident, but neither the proposed failure mechanism nor an upstream explanation was established.
- Contract mismatch. Both rounds proposed H1 columns and H2 source decline. Qwen named transformation, weakened H1 twice, selected null twice and returned insufficient evidence twice. H1 cited the actual configuration, source, run and stage logs. The comparison showed a missing required unit_price column and a failed contract stage. The verifier reopened the unsupported weakening of H1. H2 was initially open and then correctly weakened because the manifest value did not fall below the previous value. The model listed an already retrieved configuration ID as missing. Tool argument checks blocked malformed requests for changes, quality and configuration. The necessary records were visible. There was no invalid selection in this final attempt. A null selection and classification disagreement prevented publication before the confidence threshold could matter. The independent incident decision was correct. The observed downstream skip remains an inference about propagation.

### Final regression and release gate

Project discovery ran 107 tests in 77.231 seconds. 106 passed, including five new follow-up regressions and 101 of the previous 102. The sole error was WinError 1314 at tests/test_integration.py line 148 during physical symlink creation. The tampered-content check passed before the fixture error. A symlink-capable runner is still needed to exercise the final rejection assertion unchanged. All 20 benchmark tests passed in 0.100 seconds. Git whitespace checks passed.

Keep the verifier and its safeguards under review. Before submission, require an end-to-end verified technical diagnosis for the contract control and a passing physical-link check. The live sample is small and includes development cases. Zero observed unsupported primaries cannot establish general reliability. No Level 2 actions, commits, pushes or merges were performed.
