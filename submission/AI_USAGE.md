# AI usage declaration

The three [submission samples](README.md) ran on AgentTrace code revision `42ba862` using Python 3.14.2 on Windows and Ollama 0.40.26 with local `qwen2.5:7b`. The repository's recommended setup uses Python 3.12. Each sample uses a project-authored synthetic fixture.

LangGraph and Qwen generate and assess Level 1 hypotheses. Level 2 uses Qwen to generate or rank eligible recommendations. Deterministic code scopes evidence, checks claims, searches supported edits, runs acceptance tests, and records approval decisions. Both Case 16 revisions selected a bounded-search patch that passed the supplied SQL checks. Models produced no system mutations.

| Run | Stage | Model calls | Input tokens | Output tokens | Wall time (s) |
| --- | --- | ---: | ---: | ---: | ---: |
| [Case 01](case-01/usage.json) | Investigation | 2 | 1,720 | 252 | 80.525 |
| [Case 01](case-01/usage.json) | Remediation | 1 | 338 | 43 | 13.386 |
| [Case 16, revision 1](case-16-r1/usage.json) | Investigation | 2 | 1,787 | 256 | 56.207 |
| [Case 16, revision 1](case-16-r1/usage.json) | Remediation | 1 | 313 | 81 | 16.803 |
| [Case 16, revision 2](case-16-r2/usage.json) | Investigation | 2 | 1,847 | 241 | 72.731 |
| [Case 16, revision 2](case-16-r2/usage.json) | Remediation | 1 | 325 | 63 | 8.427 |

Wall times are reported per stage and include local processing. These records do not capture peak memory or CPU utilization. The model ran on localhost, and the packages record no external inference services. The historical evaluation uses different runs and is documented separately.

Codex assisted with development, repository review, preparation of this submission documentation, and verification of the exported examples. The tables above measure the AgentTrace application runs.
