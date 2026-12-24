# Contract proposals for Member 1 review

These proposals are local to the experiment. None are active in the graph.
Approval is needed before changing the production schema, handling of invalid
responses, tool routing, confidence scoring or public report format.

## Proposed constraints

1. Keep the existing object shapes, required fields, tool allowlist and ban
   on extra properties. Enumerate the nine playbook IDs plus unknown.
   Restrict status to supported, weakened or open and decision to
   real_incident, technical_false_alarm or insufficient_evidence.
2. Restrict generated IDs to H1 through H4. Require two to four nonempty
   hypotheses with distinct IDs. Bind verifier assessment IDs and selection
   to the actual candidates. Selection may be a JSON null. Reject literal
   strings such as "null", combined IDs and invented alternatives.
3. Bind all evidence references to records visible in that call. Disallow
   duplicate references in a list. Require a citation for every causal step
   and supported or weakened assessment. Open alternatives and provisional
   hypotheses can have empty lists.
4. Apply application checks after parsing. Require each candidate exactly
   once and a non-null selection to be the sole supported candidate. Null
   remains permissible if unique support is inadequate. Preserve the
   original response in a restricted sanitized audit record and surface
   violations. Never coerce values, drop unknown IDs or auto-select a cause.

## Decisions still needed

- Decide whether invalid outputs should stop the graph, use a bounded retry
  with explicit errors or produce an unverified report. Current production
  citation handling may discard references or downgrade a status. This
  benchmark does neither. Offline flags have no effect on production.
- Confirm backend support and latency for dynamic enums before enabling
  constrained decoding. Offline rejection counts measure existing outputs,
  not how generation would change with strict decoding. For an empty ID
  scope, stop or design an explicit empty-evidence response.
- Decide how to identify a revised idea when IDs are reused. An optional
  predecessor ID, revision action and supporting or contradicting evidence
  would make the history auditable. Current comparisons require reading
  the text. A stable ID alone does not prove continuity.
- Consider separate structured fields for assumptions, missing checks and
  the reason for abstention. Multiple proven causes require a representation
  beyond one selected ID. Preserve human review of factual support. An ID
  enum cannot prove that a cited observation supports the claim.
