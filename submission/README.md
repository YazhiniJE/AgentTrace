# AgentTrace submission samples

These exports come from synthetic practice incidents run on AgentTrace code revision `42ba862`. The repository contains the fixtures and the tools to reproduce the runs. The [AI usage declaration](AI_USAGE.md) records the actual model usage for each sample.

| Sample | Approval package | Reasoning trace | Usage |
| --- | --- | --- | --- |
| Case 01. A failed shutter task with unfinished prerequisites | [JSON](case-01/approval.json) · [Printable review](case-01/review.html) | [Trace](case-01/trace.json) | [Usage](case-01/usage.json) |
| Case 16, revision 1. A SQL filter excludes records at the boundary | [JSON](case-16-r1/approval.json) · [Printable review](case-16-r1/review.html) | [Trace](case-16-r1/trace.json) | [Usage](case-16-r1/usage.json) |
| Case 16, revision 2. A reviewer requests three additional checks | [JSON](case-16-r2/approval.json) · [Printable review](case-16-r2/review.html) | [Trace](case-16-r2/trace.json) | [Usage](case-16-r2/usage.json) |

Open the printable reviews from a local checkout. The JSON packages include the incident, diagnosis, evidence, recommendation, risk, validation, rollback, and review status. The traces record observable tool calls, hypothesis assessments, evidence references, validation results, and selection decisions. Revision 1 preserves the request for further investigation. Revision 2 records what was rechecked and awaits a new review. The samples record no applied changes.

## Reproduce

Follow the [model setup](../README.md#level-2-quick-start), activate the virtual environment, and run the commands below from the repository root. Use the package ID printed by the Case 16 command in place of `PACKAGE_ID`.

```sh
python level2.py --case schedule --model qwen2.5:7b --output reports/reproduce-submission
python level2.py --case validation --model qwen2.5:7b --output reports/reproduce-submission
python level2.py --review PACKAGE_ID --decision investigate --reviewer 'Submission demo reviewer' --comment 'Check the SQL filter boundary with the three additional acceptance cases.' --output reports/reproduce-submission
python level2.py --case validation --parent PACKAGE_ID --model qwen2.5:7b --output reports/reproduce-submission
```

The commands create new package IDs, timestamps, and measured usage. In the dashboard, the same workflow is **Case 16 → Run → Approval → Request investigation → Run further investigation**. The [historical evaluation](../docs/LEVEL_2_EVALUATION.md) covers a separate set of project-authored synthetic cases.
