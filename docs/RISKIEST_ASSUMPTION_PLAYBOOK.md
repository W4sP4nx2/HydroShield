# Riskiest assumption playbook

Researcher: **LWIN NAING KYAW**  
Status date: 2026-11-30

## Purpose and claim ceiling

We use this playbook to test the weakest links in HydroShield's theory of
change before adding model, infrastructure or financing complexity. Our narrow
first use case remains one future authorized drinking-water treatment site, one
heavy-rainfall or flood-related period, one site-approved raw-water turbidity
rule and one read-only operator acknowledgement workflow.

Public datasets and fixture tests can establish reproducibility and failure
behavior. They cannot establish target-site validity, operator demand, faster
acknowledgement or climate impact. We may conduct bounded customer conversations
now, but we will not request target data or conduct operator research until a
real entity provides written scope and the protocol passes review.

## The two riskiest connections

| Risk | Theory-of-change connection | Why it may fail | Smallest credible test | Decision rule |
| --- | --- | --- | --- | --- |
| A — evidence feasibility | Authorized, semantically aligned records → one trustworthy traceable case | Units, clocks, methods, station identifiers, revisions or permissions may not align | Now: reproduce the public benchmark and deterministic replay, including missing, invalid and conflicting fixtures. Later: audit a bounded authorized schema sample and dictionaries. | Stop or quarantine any source whose authority, meaning, scope or join cannot be traced. |
| B — operator value | Traceable case → faster qualified acknowledgement without excess false reviews or misses | Existing alarms and procedures may already solve the problem, or the added context may increase workload or confusion | Now: ask a named role about the current workaround. Later: freeze a comparable baseline and run an authorised paired study with independent adjudication. | Retain unacknowledged cases and report coverage, median, p90, false and total reviews per eligible station-day and missed cases. Narrow, pivot or stop if the burden or safety rule fails. |

Risk A is the current test. Risk B remains an untested field hypothesis. A
technically correct replay is not evidence that an operator needs or benefits
from the workflow.

## Current test: public readiness

We will:

1. freeze dataset and checkpoint terms, provenance, dependency groups and an
   independent holdout;
2. reproduce the public benchmark from a clean environment and retain its
   configuration, hashes, output and failure slices;
3. replay normal, triggered, missing, stale, wrong-unit, wrong-scope and
   conflicting-evidence cases;
4. verify that supplied invalid evidence fails closed and that a camera or
   satellite observation cannot identify contamination or open the water-
   quality case by itself; and
5. review the complete local path on the named 8 GB Mac before any model or
   runtime claim. Customer interviews do not depend on this gate.

Passing this test permits a bounded authorization request. It does not permit a
deployment, operator-time claim or climate-impact claim.

## If the assumption changes, what opportunity opens?

If a traceable case does **not** reduce acknowledgement time, we will remove the
time-saving proposition rather than tune the claim. The reusable opportunity is
then a research and utility **evidence-provenance and data-readiness audit
toolkit**: source contracts, missingness and clock checks, revision tracking,
case reconstruction and reproducible metric receipts. We would test that
narrower value with data stewards, quality teams and researchers before
building an operational interface.

If satellite or camera context adds no measurable routing value, we will keep
the deterministic turbidity workflow and remove that optional context from the
first study.

## People, projects and systems around us

These are unconfirmed ally roles, not named partners or endorsements.

| Ally role | Contribution we need | Earliest appropriate request |
| --- | --- | --- |
| 1. Duty operator | Explain the notice-check-acknowledge workflow and workload limits | Now, discuss the current process without requesting records; later, review a case only under study authorization |
| 2. Water-quality or operations manager | Define the decision boundary, baseline and safe stop rules | Now, discuss one recent decision; later, approve the bounded study protocol |
| 3. Utility data steward | Confirm authority, dictionaries, retention and permitted joins | Only after interest and written scope, provide a bounded schema sample |
| 4. IT/OT security lead | Review isolation, identity, audit, fallback and recovery | Before any target intake or shadow study |
| 5. Laboratory or quality-assurance specialist | Separate screening context from method-specific confirmation | Review laboratory fields, qualifiers and claim language |
| 6. Independent water researcher or statistician | Challenge definitions, denominators, confounding and interpretation | Now, review the public protocol without requesting private data |
| 7. Hydrometeorology or remote-sensing specialist | Review GPM/Sentinel quality, alignment and context limits | Review the bounded public satellite receipt |
| 8. Municipal civil-protection or resilience practitioner | Explain flood coordination and infrastructure dependencies | Later, review relevance without treating HydroShield as flood control |
| 9. Community or public-health representative | Test whether explanations, risks and access needs are understandable | Before a field study, review communication and participation design |
| 10. Patient-capital or ecosystem connector | Explain validation support, technical assistance and governance expectations | Only after the technical and user problem is evidenced |

### First ally action

This week we will ask one independent water-quality researcher or thesis adviser
to review the two risk connections, outcome definitions and stop rules. The
observable result is a written review identifying whether the test can
distinguish reproducibility, target validity and operator benefit. If it cannot,
we will revise the protocol before external outreach.

## Context-only funding hypothesis

Patient grants or technical assistance may later support independent validation,
accessibility work and community participation. Blended or concessional finance
is not an MVP feature, current revenue model or substitute for demand evidence.
We will start from the validated problem and local governance needs, not from a
financial instrument.

## Learning log

Append one row after each material test or review. Link to the evidence receipt;
do not paste sensitive target data into this repository.

| Date | Assumption ID | Test or review | Participant role or source | Expected observable result | Evidence receipt | Result | Interpretation | Decision: continue, narrow, pivot or stop | Owner and next action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| — | — | — | — | — | — | — | — | — | — |

We treat observations as records of what occurred. Interpretations explain what
those observations may mean and must remain separately labeled. A changed
assumption, artifact, protocol or scope starts a new log entry rather than
overwriting the earlier result.

## Review cadence

We review the playbook at every readiness gate and before any thesis claim is
upgraded from **Expected** to **Estimated** or **Measured**. The detailed risk
register remains in [Critical gaps and riskiest assumptions](CRITICAL_GAPS_AND_ASSUMPTIONS.md),
and the accessible theory-of-change view is in the [system diagrams](../DIAGRAMS.md).
