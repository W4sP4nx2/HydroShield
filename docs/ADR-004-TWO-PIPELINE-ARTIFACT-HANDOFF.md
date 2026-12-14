# ADR-004: two pipelines connected by a signed artifact handoff

The compact operational reading of this decision, including current endpoints,
startup commands and open gaps, is in the
[`technical guide`](TECHNICAL_GUIDE.md).

Status: accepted, critical architecture decision  
Date: 2026-11-27

Deployment amendment: ADR-011 preserves the two-pipeline handoff but supersedes
the fixed 8 GB product constraint with named, measured deployment profiles.

## Context

HydroShield currently contains data contracts, model-development utilities,
release validation, a local service, case evaluation and pilot metrics. Without
one explicit boundary, training code, runtime behavior and thesis outcomes can
be mistaken for one pipeline, and a notebook result can be mistaken for a
deployable product result.

The architecture must remain compact under an accepted deployment profile and
the current zero-dollar training budget. It also needs one traceable connection between development and
operation, with named outputs and indicators on both sides.

## Decision

Use two independently executable pipelines connected by exactly one promoted
artifact contract:

1. **Pipeline A — Evidence to release candidate.** A batch, pipes-and-filters
   workflow qualifies authorized data, freezes groups and thresholds, trains or
   selects the smallest justified detector, evaluates it and assembles a signed
   release bundle.
2. **Pipeline B — Release to pilot evidence.** A local, fail-closed service
   validates the bundle, evaluates scoped evidence, routes a possible incident
   to an operator and produces frozen pilot outcome tables.

The connector is the signed release bundle already validated by
`hydroshield.release_bundle`. Pipeline B never imports a notebook, training
framework or mutable training directory. Pipeline A never writes operator
outcomes or starts the service. The visual contract is
[Figure 0 in `DIAGRAMS.md`](../DIAGRAMS.md#figure-0-two-connected-pipelines).

## Pipeline A contract: evidence to release candidate

| Contract field | Decision |
| --- | --- |
| Inputs | Written authorization, immutable source inventory, source dictionaries, expected-observation registry, dependency groups, outcome protocol and optional reviewed masks |
| Stages | Source audit and quarantine → canonical tables → equation receipt and split audit → transparent baseline → optional justified model → grouped evaluation → calibration/parity/Mac benchmark → human promotion |
| Result | One immutable release bundle containing data-readiness, detector/model, calibration, evaluation and policy-snapshot artifacts with hashes, runtime profile, approved scopes and human approval |
| Indicators | Completeness (C_j), validity (V_j), zero group leakage (L=0), diagnostic PSI, event recall within the operator review budget, calibration, optional Boundary F1/IoU, ONNX parity, warm p95 latency and peak RSS |
| Hold condition | Any missing authority, contract error, receipt tampering, group or duplicate leakage, failed evaluation, missing calibration, parity/resource failure or absent matching approval |

Pipeline A output is a **candidate artifact**, not a field result. Public proxy
data and notebook fixtures can exercise the stages but cannot produce a
production release.

## Connector contract: signed release bundle

The bundle is the only automatic handoff. It binds:

- release ID and schema version;
- approved jurisdiction, basin and station scopes;
- source-contract, detector/model, calibration, evaluation and policy revisions;
- artifact paths and SHA-256 digests;
- runtime profile and feature flags;
- named approver and UTC approval time; and
- signature validated before analysis is enabled.

Changing any referenced artifact, policy, scope or runtime creates a new
candidate. A previous approval cannot authorize it. If the bundle is absent,
invalid, stale, out of scope or incompatible, Pipeline B exposes health only and
does not fabricate an analysis.

## Pipeline B contract: release to pilot evidence

| Contract field | Decision |
| --- | --- |
| Inputs | Valid signed bundle, scoped source references, effective approved SOP evidence, operator identity, independently registered eligible station-days and frozen pilot protocol |
| Stages | Bundle/runtime gate → source and exact-scope validation → deterministic case evaluation → optional approved retrieval/formatting → operator acknowledgement and disposition → frozen case/metric tables |
| Result | Revision-linked case receipts, cited operator alert/review records, acknowledgement/disposition records and a frozen pilot metric table suitable for accessible figures |
| Indicators | Median and p90 acknowledgement minutes, acknowledgement coverage and unacknowledged count, false and total reviews per eligible station-day, missed events, exact-scope/citation accuracy, unsupported-claim rate, service error rate, p95 latency, peak RSS and measured availability/recovery indicators when applicable |
| Hold condition | Invalid bundle, missing trigger, cross-scope or stale evidence, unsupported action/citation, unavailable operator route, excessive review burden, safety stop rule or failed service/resource gate |

Pipeline B produces the two thesis outcomes: acknowledgement-time change and
false-review burden. Technical service and RAG measures are supporting release
indicators, not substitutes for those outcomes.

## Feedback and revision rule

Pilot evidence does not stream directly into training. A human-reviewed change
request may create a new authorized dataset/protocol revision for Pipeline A.
This prevents outcome leakage, silent online learning and model changes that
bypass the original holdout and approval boundary.

The minimum lineage is:

```text
data revision + code revision + protocol revision
  -> release ID
  -> case/review IDs
  -> pilot metric-table revision
  -> human-reviewed change request
  -> next candidate revision
```

## Current implementation mapping

| Architecture element | Existing implementation | Current evidence state |
| --- | --- | --- |
| Data/equation gates | `hydroshield.readiness`, `hydroshield.evaluation.data_quality`, `hydroshield.evaluation.thesis_contract` | Fixture-tested; authorized target receipt missing |
| Pre-training decision | `hydroshield.pretraining_review` | Fixture-tested; production Git/evidence approval missing |
| Release connector | `hydroshield.release_bundle` | Signature/tamper failure paths tested; target bundle missing |
| Local service and cases | `backend/app`, evidence and policy contracts | Fail-closed fixture behavior tested; target policy corpus and operator identity missing |
| Pilot outcomes | `acknowledgement_time_summary`, `acknowledgement_time_comparison`, `false_reviews_per_station_day` | Arithmetic and denominator behavior tested; target baseline/shadow records missing |

## Consequences

- The architecture stays compact: no workflow platform, feature store, online
  learning loop, second model-serving stack or agent control plane is required.
- Training dependencies remain outside the backend and edge runtime.
- Every transition has a typed, revision-bound result rather than an informal
  notebook handoff.
- Development indicators cannot be reported as pilot outcomes.
- Pilot findings can inform the next revision only through a controlled human
  decision.
- The architecture remains honest but not deployment-ready until target data,
  target artifacts, a target-Mac benchmark, approved policy and pilot outcomes
  exist.

## Rejected alternatives

- **One end-to-end notebook:** rejected because hidden state, training/runtime
  coupling and unclear evidence authority undermine reproducibility.
- **Direct model-to-service copy:** rejected because it bypasses calibration,
  evaluation, scope, policy and human promotion.
- **Agent-orchestrated automatic promotion:** rejected because probabilistic
  review cannot own training, publication or operational authority.
- **Automatic retraining from pilot cases:** rejected because it creates label,
  outcome and approval leakage.

## Verification

The decision is enforced by release-bundle tamper tests, pre-training review
tests, service health-only behavior, notebook clean-run tests, pilot-metric
denominator tests and the local documentation-link regression test. Real target
evidence remains an external gate and is not simulated into a pass.
