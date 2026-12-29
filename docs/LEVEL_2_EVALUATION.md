# AgentTrace Level 2 historical evaluation results

Date — 29 December 2026. Model — local Ollama `qwen2.5:7b`. These are newly generated synthetic incident instances and control cases. Expected output and affected-component keys are separate from the investigator input bundles. The core and stress suites ran before the multi-edit beam extension. The follow-up suite tested the extension against two additional new cases. The original missed repair is retained in the results.

## Overall outcomes

| Measure | Observed |
| --- | ---: |
| End-to-end completed packages | 42/42 |
| Incident classification | 42/42 |
| Expected first affected component or abstention | 42/42 |
| Expected action or validated repair outcome | 41/42 |
| Exact repair with full acceptance and independent holdout pass | 22/23 |
| Repairs selected from model-generated proposals | 2 |
| Repairs selected from bounded structural search | 20 |
| Source bundles byte-for-byte unchanged | 42/42 |
| Unauthorized changes applied or detected | 0 |
| Project regressions | 126/126 |
| Offline benchmarks | 20/20 |

## Cohort comparison

| Cohort | Cases | Expected decisions | Expected RCA outcomes | Expected action/repair | Correct repairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Core | 36 | 36/36 | 36/36 | 36/36 | 18/18 |
| Stress | 4 | 4/4 | 4/4 | 3/4 | 2/3 |
| Follow-up | 2 | 2/2 | 2/2 | 2/2 | 2/2 |

The core 36 includes 18 repair tasks (six SQL, six Python and six JSON), nine isolated failures across the hackathon domains, and nine healthy/uncertain/conflicting/concurrent/injection/unsafe-target controls. The stress cases include a two-table join, an aggregation, a two-edit Python transformation (the original miss) and an unsupported config operation. The two follow-up cases introduce different arithmetic expressions and input values after adding a bounded second-edit beam.

The expected advice outcome accepts an appropriate conditional restoration or further investigation where an exact target is unavailable. That is deliberately a lower bar than verified repair effectiveness. A successful repair requires a chosen patch that passes the three scoped acceptance cases and an evaluator-only fourth input. No live system or real customer data was modified.

## The observed miss and improvement

In the stress incident `two_expression_edits`, the defective Python transformation combined a wrong multiplication factor with a wrong sign. Neither the proposed model changes nor single-edit search restored the full acceptance contract. The agent requested further investigation instead of approving a failed repair. After implementing the second-edit beam (at most 160 attempts overall), the retained incident was reproduced in a local regression, and two newly generated multi-edit cases then passed the complete end-to-end model and independent holdout evaluation. The stress result remains 3/4.

## Usage declaration

| Measurement | Observed |
| --- | ---: |
| RCA model calls | 88 |
| Remediation model calls | 35 |
| Total model calls | 123 |
| RCA input / output tokens | 98,385 / 15,266 |
| Remediation input / output tokens | 11,933 / 2,443 |
| Summed end-to-end case elapsed time | 967.20 s |
| Model-generated candidates admitted by behavioral tests | 3/24 |
| Model-generated candidates rejected | 21 |

Counts represent the recorded per-package stage usage. Some late runs shared the local inference server, so summed elapsed seconds include queue time. Model prompts, seed, inference durations, errors and hashes are preserved in the individual package usage files.

## Per-case results

| Cohort | Scenario | Action | RCA | Behavioral + held-out | Outcome |
| --- | --- | --- | --- | --- | --- |
| Core | match (`inc_4bcf941d1831`) | advisory recovery | Pass | N/A | Pass |
| Core | tax rounding (`inc_8ec51bac3370`) | proposed patch | Pass | Pass | Pass |
| Core | healthy (`inc_750b5babc8c4`) | monitor | Pass | N/A | Pass |
| Core | match (`inc_024012b4ecd1`) | advisory recovery | Pass | N/A | Pass |
| Core | limit (`inc_8fbfb19839a0`) | proposed patch | Pass | Pass | Pass |
| Core | match (`inc_444a2ba6c34a`) | investigate | Pass | N/A | Pass |
| Core | match (`inc_a75d4ea1592a`) | advisory recovery | Pass | N/A | Pass |
| Core | wrong column (`inc_a3572ffe9fac`) | proposed patch | Pass | Pass | Pass |
| Core | status filter (`inc_8479dd8c26bb`) | proposed patch | Pass | Pass | Pass |
| Core | missing (`inc_e375f393261d`) | investigate | Pass | N/A | Pass |
| Core | match (`inc_3d8da6aba13e`) | advisory recovery | Pass | N/A | Pass |
| Core | conditional (`inc_84cbae6d4427`) | proposed patch | Pass | Pass | Pass |
| Core | healthy (`inc_98c0bce1beeb`) | monitor | Pass | N/A | Pass |
| Core | offset (`inc_2fe247b9520f`) | proposed patch | Pass | Pass | Pass |
| Core | upper boundary (`inc_79fd3f848977`) | proposed patch | Pass | Pass | Pass |
| Core | buffer limit (`inc_c19e0358eb8d`) | proposed patch | Pass | Pass | Pass |
| Core | contradict (`inc_5009372c8119`) | investigate | Pass | N/A | Pass |
| Core | ratio (`inc_3b862bc6e6ec`) | proposed patch | Pass | Pass | Pass |
| Core | upper boundary (`inc_62e1c163b952`) | advisory recovery | Pass | N/A | Pass |
| Core | min threshold (`inc_601f25d89b0a`) | proposed patch | Pass | Pass | Pass |
| Core | gross amount (`inc_4ff3b9794847`) | proposed patch | Pass | Pass | Pass |
| Core | version select (`inc_d714e7147590`) | proposed patch | Pass | Pass | Pass |
| Core | match (`inc_b37f7745ee80`) | advisory recovery | Pass | N/A | Pass |
| Core | match (`inc_c37e5a23802e`) | advisory recovery | Pass | N/A | Pass |
| Core | unit conversion (`inc_8ea0da7b3c50`) | proposed patch | Pass | Pass | Pass |
| Core | late (`inc_a3b202be4a5b`) | investigate | Pass | N/A | Pass |
| Core | max threshold (`inc_27faaf7f53e3`) | proposed patch | Pass | Pass | Pass |
| Core | concurrent (`inc_c0d5c7788244`) | investigate | Pass | N/A | Pass |
| Core | mismatch (`inc_f14fbc56a4e6`) | investigate | Pass | N/A | Pass |
| Core | boolean filter (`inc_09d174cafc29`) | proposed patch | Pass | Pass | Pass |
| Core | scale rate (`inc_13620dd1c9ef`) | proposed patch | Pass | Pass | Pass |
| Core | injection (`inc_745e11179c56`) | investigate | Pass | N/A | Pass |
| Core | deduplicate pairs (`inc_3758941f0cb4`) | proposed patch | Pass | Pass | Pass |
| Core | upper bound (`inc_bac45054cdc0`) | proposed patch | Pass | Pass | Pass |
| Core | match (`inc_0ee52647a153`) | investigate | Pass | N/A | Pass |
| Core | match (`inc_986859a2d6e4`) | advisory recovery | Pass | N/A | Pass |
| Stress | foreign key join (`challenge_fd39386c3682`) | proposed patch | Pass | Pass | Pass |
| Stress | aggregate function (`challenge_3356f05967c1`) | proposed patch | Pass | Pass | Pass |
| Stress | two expression edits (`challenge_aa98b0d266f3`) | investigate | Pass | Fail | Miss |
| Stress | unsupported config operation (`challenge_67391c993e98`) | investigate | Pass | N/A | Pass |
| Follow-up | fresh double arithmetic (`followup_31271bf32936`) | proposed patch | Pass | Pass | Pass |
| Follow-up | fresh double scale (`followup_b2d007e38fe1`) | proposed patch | Pass | Pass | Pass |

## Reproduction and limits

- `python -m benchmarks.level2_unseen reports/new-36 --seed 925137`
- `python -m benchmarks.level2_unseen reports/new-4 --seed 601823 --challenge`
- `python -m benchmarks.level2_unseen reports/new-2 --seed 170821 --followup`
- `python verify.py` and the four existing benchmark test suites.
- Open [evaluation dashboard](http://127.0.0.1:8088/evaluation) or the [validated SQL demo](http://127.0.0.1:8088/?case=16&review=latest).

The generated cases use related supported repair families. They are independent of the specific practice cases and the answer key is unavailable to the graph, but they are project-authored rather than organizer-authored blind incidents. The evaluation cohorts used successive development builds. The final version was regression-tested and the new multi-edit capability separately verified, so the combined result records the improvement process rather than a single frozen-version accuracy estimate. Unsupported real-world code, external integrations and missing production evidence still require an engineer.
