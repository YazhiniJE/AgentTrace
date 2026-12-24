# Stage 3 development findings

[Protocol and commands](README.md)

These are four known development cases. No independently authored test set
was supplied. The following semantic judgments are assistant review of the
sanitized text, pending independent human evaluation. Exact field scores
come from the offline grader. No candidate graded a response.

## Baseline and changes

The preserved Stage 2 text contained several
failure patterns. In B, 3B returned the literal selection "H2 or null" while
supporting H1. In C it claimed lost bookings and unchanged demand from a
displayed count. In D, 7B supported both faults but returned "H1 or H2".
Both missed the structural mismatch domain in A. These errors motivated
explicit uncertainty, mechanism classification and selection instructions.

The new original and candidate calls used the frozen
original prompts. The original rerun is the comparison baseline because
generation can vary even with a fixed seed. Version 1 described each field
without the original output example. Both models scored zero of nine on
revision status matches. 7B substituted an evidence ID for a hypothesis ID
in every revision. In A it even used real_incident as an assessment status.
In C both models reported insufficient evidence but asserted the competing
explanations as events. The broad schema accepted all of this. Reject v1.

## Version 2

The refined run restored a JSON example, separated
candidate IDs from evidence IDs and paired provisional mechanisms with
specific checks. Each model produced a possible explanation and a check
in every initial statement. This is an improvement in how uncertainty is
expressed. It does not prove that the checks would distinguish causes.
7B still cited symptom records for speculative mechanisms and missed a
plausible benign alternative in C. 3B used the tool name get_metrics as
an evidence ID in A.

| Case | 7B revision | 3B revision |
|---|---|---|
| A | Identified the contract mismatch but classified the confirmed failure as a technical false alarm and labeled the domain code. Both the original and v2 missed schema. | Claimed the file was never delivered despite E-2 confirming arrival. Left both candidates open. |
| B | Correctly selected authentication failure using E-3 and E-4 and rejected a universal outage with E-5. The causal chain stopped at the failed fetch. | Claimed all clients were blocked despite E-5. Returned gateway outside the domain vocabulary. |
| C | Kept both candidates open and abstained. The chain copied the placeholder "observed event" and omitted E-4, which identifies the missing source data. | Improved the decision and statuses but still asserted both unverified outcomes using E-4 as evidence. |
| D | Matched all three statuses but used E-2, a simultaneous failure, to weaken a shared cause. E-3 through E-5 distinguish the faults. Selected only H1 and omitted the west fault from the summary. | Accurately repeated the observations but left every candidate open despite two demonstrated failures. |

All 7B v2 selections were syntactically valid. Selection accuracy stayed
at three of four. Correctly choosing a single ID still requires evidence
that one cause explains the signal. On 3B, key citation hits fell from
two of four to zero. Neither model improved the domain score with v2.

## Focused 7B verifier and recommendation

The focused verifier changed only revision instructions
relative to the original comparison. It recovered the schema label in A
but abstained despite unique support. It correctly linked the rejection to
expiry in B. In C it asserted omitted bookings with no independent counts.
In D it correctly cited both regional failures, then asserted a shared
outage with an empty citation list despite leaving that explanation open.
The null selection alone would hide this hallucination.

Across 52 unique local calls all outputs passed the JSON contract.
Version 2 used explicit Possible and Check markers in 14/14 initial 7B
statements and 16/16 on 3B. These are formatting counts. Neither version
demonstrated consistently relevant citations or a general classification
gain. Median 7B revision time fell from 30.60 to 21.59 seconds with v2
while revision output fell from 978 to 580 tokens. Across both phases,
median 7B call time rose from 23.04 to 23.48 seconds. Timing is descriptive
given a single pass and sequential model loading.

Retain the production baseline. Carry v2 into independent evaluation as
a challenger, with separate review of initial hypothesis quality and
revision accuracy. Require contradiction and multi-fault review even for
syntactically valid selections. The [contract limitations](README.md)
need joint review before using these outputs for automated decisions.
