# Current limitations and next steps

Status date: 2026-12-03

## Honest phase statement

HydroShield has an implemented and fixture-tested local architecture, an
exploratory public-data audit and an external model-candidate audit. It has not
completed the controlled ten-image GPU overfit gate, trained a promotable target
model, measured target-site accuracy, completed a deployment-profile benchmark,
or run a utility pilot.
The system must not be described as a contamination detector or field-validated
product.

The first validation use case is now narrower than the broader architecture:
one future authorized treatment site, one heavy-rainfall/flood-related period,
one raw-water turbidity rule and one duty-operator acknowledgement workflow.
Satellite data are optional context; they do not trigger the case or identify a
contaminant. `FLOOD_CONTEXT`, cameras and broader multi-station workflows remain
later research capabilities, not evidence for this first use case.

For public vision, 1,325 MaSTr1325 image/mask pairs and an exact noncommercial
SegFormer run authorization exist outside Git. Structural and visual EDA passed;
human acceptance of 22 duplicate-review groups remains pending. The controlled
project, data and authorization hashes have not completed setup together in one
Colab runtime, and no controlled gradient update has run. A separate external
folder contains weights described as a partial CPU run and a structurally valid
ONNX graph. The read-only audit holds that candidate because the external label
code includes a nonzero mapping that turns sky and ignore regions into water,
no receipt binds the candidate to reviewed code, the split is absolute-path,
hash-free and ungrouped, and machine-readable run evidence is absent.

### Verified public-vision checkpoint

| Evidence item | Verified state | Meaning |
| --- | --- | --- |
| Pairing and integrity | 1,325 images, 1,325 masks, zero orphan files; archive, manifest and per-file SHA-256 recorded | Sufficient to begin a controlled exploratory experiment after the remaining gate; not evidence of deployment fitness |
| Label contract | `1=water`, `0/2=background`, `4/255=ignore`; 1,325 structural rows passed | The supervised task is water segmentation only, never contamination classification |
| Current split | 1,065 train, 131 calibration, 129 test | Exploratory only because publisher camera/sequence groups are unavailable |
| Duplicate review | 63 samples in 22 dHash groups; accessible HTML evidence index, local schema-bound reviewer worksheet and PDF packet exist | Accountable human decisions and server-side validation are still required before refreezing the manifest |
| Decision draft | Conservative recommendations exist for all 22 groups, but validation returns 29 errors, no receipt and `training_permitted=false` | AI recommendations are review aids, not decisions; the reviewer must replace every placeholder rationale and attest the result |
| Environmental coverage | No lighting, rain, glare, weather or turbidity tags; no genuine dry/no-water set | Slice performance, hard-negative behavior and operational false-review burden cannot yet be estimated |
| Target evidence | No authorized fixed-camera utility data or laboratory-confirmed contamination labels | No target-site, contamination, drinking-water-safety or climate-impact claim is permitted |
| Local implementation verification | Full local suite passes with five optional dependency skips; isolated LangGraph arm 5/5; read-only API smoke 20/20; reviewer worksheet passes desktop/mobile browser and server-side export validation | Deterministic software behavior is evidenced on fixtures; model learning and field value are not |
| Training state | Shape-only ten-sample wiring passes; no controlled gradient update | The ten-image finite-gradient and same-ten water-IoU gate has not run |

The immediate analytics pain point is therefore **independence and
representativeness, not row count**. Related frames may cross the exploratory
split, every image already contains substantial water, and the dataset has no
environmental slice labels. A high aggregate IoU could therefore measure scene
similarity and majority conditions rather than transferable water-boundary
performance. The ten-image `water IoU >= 0.95` threshold is only a pipeline
learnability check on those same ten samples; it is not a generalization or
product-performance result.

“Fixture-tested” is deliberate: it covers declared behavior on synthetic
fixtures and public examples. It does not mean target utility data have been
tested or that a trained detector works. See the
[thesis evidence and claim ledger](research/EVIDENCE_CLAIM_LEDGER.md).

## What exists

- source and policy schemas with exact-scope validation;
- water-quality and flood-context case types, explicit primary triggers, optional
  vision status, reference-only payloads, and claim ceiling;
- hard data/model/service readiness gates, robust station-rule evaluation,
  signed release validation, and a health-only FastAPI state;
- acknowledgement-delay, explicit eligible-station-day false-review,
  segmentation, calibration, and ONNX parity metrics;
- grouped SHA-256 manifest and leakage checks, Kaggle vision orchestration, lazy local
  FastAPI/ONNX/Qdrant/Ollama components, and deterministic negative-path tests;
- an exploratory water-potability baseline and dataset exclusions with checksums;
- a read-only typed model-candidate auditor that hashes the external artifacts,
  checks ONNX structure, split portability/group fields, mask semantics and
  required run evidence without promoting or modifying the candidate;
- a non-overwriting Pydantic duplicate-review template/finalizer that binds all
  22 contact sheets and 63 flagged samples by hash, requires an accountable
  human attestation and still refuses to authorize training; an accessible
  semantic HTML review index, local schema-bound reviewer worksheet and
  deliberately invalid conservative decision draft reduce reviewer effort
  without replacing human responsibility;
- revision-bound completeness, validity, leakage and diagnostic-shift receipts
  enforced by the deterministic pre-training gate;
- an optional aggregate-only Gemini advisory adapter with no tools or approval
  authority, tested against malformed output and raw-data field injection;
- a release-gated `/cases/evaluate` API; the legacy vision endpoint is optional
  and deprecated;
- a non-persisting `/metrics/pilot/evaluate` endpoint; authenticated outcome
  import, immutable audit storage, and production graph generation remain missing.
- a bounded controlled receipt for real Sentinel-1 RTC and Sentinel-2 L2A
  clipping, alignment, quality filtering and NDWI/MNDWI execution; 48 GPM CMR
  records are pinned but pixel accumulation is still absent;
- per-figure provenance receipts and release-matched RAG authority/date/scope
  prefilters, while empirical figure interpretation and corpus quality remain
  bounded by their declared evidence class.

## What is missing

1. Written target-utility data and compute authorization.
2. One-site raw-water turbidity, sensor-health, SCADA, maintenance, process and
   available laboratory exports with units, methods, quality, timestamps,
   calibration, event groups, acknowledgements and dispositions for the first
   study. Multi-station replication is later scope.
3. Effective approved SOPs with exact scope and revision history.
4. A revision-bound public-vision cleaning/EDA receipt, plus optional
   target-camera sequences, reviewed masks, geometry history, hard negatives,
   and a frozen grouped holdout.
5. A correctly trained controlled model, calibration artifact, locked-test and
   parity receipts, signed promotion decision, and selected-profile whole-path
   benchmark. The external partial CPU files do not satisfy this item.
6. A pre-registered seasonal baseline, workload budget, shadow replay, operator
   adjudication, and stop-rule record.
7. An approved data-readiness receipt, frozen detector/calibration/evaluation
   artifacts, policy snapshot, and signed release bundle.
8. Deny-by-default named-user authentication, roles, secure transport and
   storage, secrets rotation, durable security audit, retention/deletion and
   cross-utility isolation evidence. The present optional static token is not a
   pilot identity system.
9. A governed RAG corpus and ground truth with authenticated ingestion,
   effective/superseded dates, corpus/index digests, poisoning and injection
   tests, citation/action evaluation, tombstones and a reproducible clean build.
10. A declared service/load envelope, monitoring, deterministic and manual
    fallbacks, backup/restore and incident exercises, measured RTO/RPO, and a
    whole-path capacity result on the named 8 GB Mac.
11. A separately authorized Gemini/ADK trial, frozen advisory evaluation set and
   evidence that the provider adds review value without privacy, correctness or
   latency regression. This is optional and cannot block the deterministic MVP.
12. Earthdata-authorized GPM pixels and accumulation, independent review of the
    existing Sentinel scene/alignment receipt, calibrated thresholds,
    target-event ground truth, and satellite-hidden versus satellite-shown
    operator-routing ablation.

The public Water Potability table is not enough: it has no station, timestamp,
unit, method, group, or label-provenance fields. MaSTr1325 is coastal USV
imagery, not target-utility fixed-camera evidence. BATADAL is security telemetry,
not water-quality confirmation. These sources may exercise code paths but cannot
establish product validity.

## People-centered discovery and learning gate

We design the proposed workflow around people's existing resources, realities
and needs. During the current public-evidence phase, we may ask a named role
about one recent decision and current workaround without requesting utility
records. We can also map the notice-check-acknowledge workflow, make diagrams
accessible and ask an independent researcher or adviser to challenge the
protocol. We cannot yet claim that evidence search is a material operator
problem, that a utility will adopt the workflow, or that faster acknowledgement
changes water-service or climate outcomes.

After a real entity expresses interest, the smallest credible operational study
is one bounded, authorised site and period. We will separate the operator, buyer, data owner,
IT/OT gatekeeper and independent evaluator; record observations separately from
interpretations; and log a continue, narrow, pivot or stop decision. If a
traceable case does not improve qualified acknowledgement, we will remove the
time-saving claim and test the narrower evidence-provenance and data-readiness
audit opportunity. See the
[riskiest assumption playbook](RISKIEST_ASSUMPTION_PLAYBOOK.md).

Climate-finance and philanthropy material is research context only. It does not
justify product demand, a business model, a partnership or an implementation
priority before the evidence gates above.

## Immediate work, in order

The gate-by-gate inputs, outputs and pass evidence are maintained in
[`DATA_ENGINEERING_NEXT_STEPS.md`](DATA_ENGINEERING_NEXT_STEPS.md). The accepted
minimal implementation and ClimateBench v2 disposition are in
[`ADR-002`](ADR-002-MINIMAL-DATA-ENGINEERING-AND-CLIMATEBENCH.md).
Security, RAG, recovery and scale gates are in
[`ADR-003`](ADR-003-SECURITY-RESILIENCE-AND-RAG-READINESS.md).

| Order | Deliverable | Stop condition |
| ---: | --- | --- |
| 1 | Complete the [hash-bound human duplicate-review gate](MASTR1325_DUPLICATE_REVIEW_GATE.md), regenerate one portable grouped manifest if samples are excluded, then refreeze the evidence bundle with the correct `1=water, 0/2=background, 4/255=ignore` mapping | No GPU run or performance claim while human acceptance, label semantics, grouping or hashes are unresolved |
| 2 | Verify the project, dataset and authorization hashes inside one live Colab CUDA runtime; run smoke and the ten-image overfit gate | Stop on a hash mismatch, non-finite gradient, wrong mask mapping or water IoU below 0.95 |
| 3 | Build the deterministic one-signal turbidity-case replay with provenance, missing-data warnings, operator timeline and authenticated acknowledgement audit | Stop if invalid evidence opens a case, missing acknowledgements disappear or the replay is not reproducible |
| 4 | Independently review the public benchmark, replay failure paths and selected-profile runtime envelope | Hold model/runtime claims if the technical method cannot be reproduced or safely failed closed |
| 5 | Complete the existing public-satellite receipt with GPM pixels and independent Sentinel quality/alignment review | Stop on unauthorized access, unclear lineage, invalid coverage or untraceable alignment; context remains optional |
| 6 | After a real entity expresses interest, seek a bounded one-site data/authorization scope, schema sample and dictionaries | No target intake without written scope and provenance |
| 7 | Run target contract, missingness, unit, clock, scope, sensor-health and semantic-alignment audits | Stop if joins or source meanings are untraceable |
| 8 | Freeze turbidity onset, acknowledgement, review-episode, eligible station-day, baseline and workload definitions | Stop if operators and independent reviewers cannot agree on adjudication |
| 9 | Approve named security/data/system owners, identity/RBAC, durable audit, fallback, backup and recovery evidence | No pilot with anonymous/shared access or unmeasured recovery |
| 10 | Keep RAG and optional camera work outside the first outcome study unless a later ablation justifies them | Do not let optional components delay or contaminate the one-signal study |
| 11 | Run an authorised, predefined seasonally comparable baseline and paired read-only study | Stop if the view confuses operators, increases burden, hides misses or lacks comparable coverage |

The full local test suite proves deterministic gate, schema, mathematical
metric, signature, tamper and health-only behavior on fixtures; it does not
satisfy any missing external evidence item above. The exact test count belongs
in the run receipt rather than this long-lived document.

ClimateBench v2 is not a missing product benchmark. It tests climate-model
projections, not utility anomaly-review outcomes. Its gate, holdout, leakage,
out-of-distribution and multi-metric design principles inform the thesis; its
climate variables, ensemble simulations and scores do not replace the target
utility replay or shadow pilot.

The next public-data action is authorized GPM pixel retrieval plus independent
review of the bounded Sentinel receipt under
[ADR-005](ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md). The
next field-effect dependency remains a **permissioned raw-data and policy
request**, not a larger model. Details are in
[`DATA_REQUEST_AND_PILOT_PROTOCOL.md`](DATA_REQUEST_AND_PILOT_PROTOCOL.md).
The consolidated equation, agent and data/model/service checklists are in
[`THESIS_READINESS_WALKTHROUGH.md`](THESIS_READINESS_WALKTHROUGH.md).
