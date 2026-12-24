# Proposal for Member 1

Keep this behind a disabled experiment flag until independent validation.
No graph or contract changes have been applied.

1. At the existing retry route only, after the investigator retrieves the
   next evidence, capture the IDs shown on the earlier diagnosis call.
   Preserve the previous candidates and assessments in graph state.
2. In the existing second diagnostician call, pass all updated sanitized
   records with empty candidate and previous-assessment arrays. Use an
   explicit stage parameter when selecting the schema. Production currently
   infers the stage by comparing prompt strings. Do not copy the benchmark's
   temporary module bindings into a concurrent application.
3. Apply contract validation before reconciliation. Keep unaltered raw
   proposals in the appropriate sanitized audit trail. Verify evidence
   relevance before relying on a claimed observation. The experiment uses
   a text prefix to stay compatible with the existing schema. Consider an
   explicit evidence relationship field only under a separate contract
   decision.
4. Merge as in method.py. Keep supported and plausible open candidates.
   A displaced hypothesis must be traceable to its original round, ID,
   assessment and citations. For production require semantic justification
   for weakening, not just overlap with a newly visible ID. If no eligible
   slot exists, log the unadmitted proposal for human review. Never infer
   agreement merely from shared citations.
5. Use the existing second verifier call on the merged set. Do not carry
   earlier verdicts to reused IDs. Check decision, domain, coverage,
   selection and citation validity before scoring. Reject invalid output
   explicitly. Agree on incomplete-report handling instead of silent
   repair, extra calls or fallback.
6. Keep the existing investigation deadline, retrieval ceiling, four-call
   limit and scoring safeguards. Log candidate lineage and per-stage
   elapsed time. Compare with the current route on unseen incidents with
   credible distractors, redundant evidence, different causes sharing an
   evidence record and multiple independent faults. Require human review
   of factual support, necessary retention and wrongful displacement.

The benchmark exercises the retry path unconditionally. Production may
stop before regeneration. These measurements cannot establish end-to-end
accuracy, change the retry threshold or justify automatic rollout.
