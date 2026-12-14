# HydroShield phase and architecture review

**14 December 2026 · Research and synthetic demonstration**

[Requirements](PRODUCT_REQUIREMENTS.md) · [Pilot protocol](DATA_REQUEST_AND_PILOT_PROTOCOL.md) · [MVP](MVP_ARCHITECTURE.md) · [Roadmap](../implementation.md)

## Decision first

Keep the rule and source evidence visible. A pilot needs a reviewer who can explain both the qualified case and the held case, identify missing information and select an appropriate handoff. The actual time saved, missed cases and review burden still need a controlled comparison.

| Workstream | What we can show | What blocks the next step |
| --- | --- | --- |
| Synthetic intake | One demo endpoint serves the queue and review. The [terminal](../frontend/terminal/README.md) can replay both locally. | Review with operators and establish the existing workflow baseline. |
| Evidence retrieval | [Local replay](LOCAL_REPLAY.md) with scoped Qdrant search, visible citations and optional Ollama wording. | Permission to use real procedures and an independently labeled retrieval set. |
| Satellite | [MNDWI outperformed the trained RGB models](SATELLITE_EVALUATION.md) on a held-out US event. | Reserve additional events and test bands under a new protocol. Keep inference disabled. |
| Camera | [Frozen checkpoint measured](BASELINE.md) on Lake St. Moritz. | Adjudicate MaSTr1325 duplicates before refreezing the split. |
| Brazil pilot | Public imagery and rainfall provide geographic context. | Obtain utility authorization, aligned records and independent outcomes. |

## Human-centered validation decision

We will design around the operator's existing resources, responsibilities,
connectivity, procedures and workload. We will not infer a customer problem
from the architecture or use a public benchmark as demand evidence. Permitted
people-centred work includes interviews that request no private utility data and
make no readiness or impact claim. Operational observation, records and
participant research remain behind separate written authorization.

The two weakest links are **authorized aligned records → trustworthy case** and
**traceable case → faster qualified acknowledgement within a safe review
budget**. The first requires provenance and semantic audit. The second requires
authorized operator observation and a baseline/shadow comparison. The
[riskiest assumption playbook](RISKIEST_ASSUMPTION_PLAYBOOK.md) defines the
tests, role-based allies, learning log and pivot rule.

| Gate | Evidence and people | Decision |
| --- | --- | --- |
| 1. Public evidence — current | Reproducible public benchmark, deterministic failure-path replay and independent method review | Repair or continue the research; no operator or impact claim |
| 1a. Customer problem — current | Named-role conversation about a recent decision and current workaround | Revise, stop or define one bounded next-phase owner; no data request |
| 2. Target meaning and authority | Written scope, source dictionaries, data/security owners and a small native sample | Quarantine, narrow, stop or freeze the one-site protocol |
| 3. Operator problem and outcome | Workflow observation, comparable baseline, authenticated acknowledgements, independent station-days and adjudication | Continue, redesign, pivot to an evidence-audit problem or stop |
| 4. Thesis conclusion | Revision-linked technical, workload and outcome receipts with limitations | Keep the claim Expected, upgrade it with matching evidence, or reject it |

Climate finance and philanthropy remain context only. They may later support
independent validation or participation, but they do not change the current
technical gate, create a customer, or supply outcome evidence.

## Order of work

Use the [implementation plan](../implementation.md) to separate public research, synthetic workflow testing and site validation. A model score cannot authorize a pilot. Use the following phase checks for the target utility.

## Bottlenecks by phase

| Phase | What we actually have | Main gap and next gate |
| --- | --- | --- |
| Data collection and authority | Public files, a 3,276-row Water Potability table and local audits | **Critical.** No evidenced utility authorization, representative sensor/SCADA/lab and incident records, station registry, or approved policy corpus. After a real entity expresses interest, seek a bounded permitted sample and dictionaries for target validation. |
| Preprocessing and data quality | Hashing, contracts, exploratory tabular imputation inside cross-validation, quarantine and grouping utilities | **Blocked on target semantics.** Establish source ownership, units, clock zones, sampling methods, revision and quality flags. Preserve raw data; quarantine unknown meanings. |
| Data engineering | Schemas, case assembly, manifests, example fixtures and metric functions | **High.** No evidenced target-source adapters, independently maintained eligible station-day registry, durable outcome import or real target replay. Implement the smallest source-specific adapter after a sample passes audit. |
| Feature engineering | An exploratory public-table baseline and robust telemetry-rule functions | **Premature for the target task.** Freeze what would have been available at decision time; construct lag, rolling or missingness features only after target frequency, units, timestamps and outcome definitions are known. Fit imputation and selection on training folds only. |
| Model refinement and evaluation | Baseline metrics for the public proxy; vision training and evaluation code | **Target training has not occurred.** First compare a simple frozen station rule with the smallest suitable trained baseline on grouped and time-aware development data. Keep untouched site/event/time groups and hard negatives for final evaluation. Optional vision requires reviewed masks and a separate ablation. |
| ML lifecycle and release | Manifest, split, parity, readiness and release-gate code | **Evidence missing.** No verified target run receipt, trained candidate, calibration, held-out target result, ONNX parity or full-device performance report. Capture revisions, hashes, environment, data permission and failure cases before promotion. |
| RAG evidence lifecycle | Exact basin/jurisdiction pre-filter and schema/citation/action gates on fixtures | **Critical before RAG.** No approved SOP corpus, authenticated ingestion, corpus/index manifest, supersession/tombstone proof, retrieval ground truth, prompt-injection suite or clean rebuild. Keep the deterministic template as the default. |
| Security and access | Local-first paths, minimum payload, hashes, signed release and no plant command path | **Critical before pilot.** API read authentication can be optional and static; named identities, roles, secure transport/storage, secret rotation, durable audit, retention/deletion and tenant-isolation evidence are missing. |
| Availability and recovery | Health/readiness endpoints, fail-closed cases and a manual research build | **Unproven.** The Mac, process and embedded Qdrant form one failure domain. Define a service window, availability objective, RTO/RPO and manual fallback; then test monitoring, fault handling, backup and restore. |
| Backend and deployment | Case evaluation, pilot-metric calculation, evidence-ingestion and health endpoints with fixture tests | **Later but real.** Case evaluation requires a ready release; pilot metrics do not. Evidence ingestion writes to the local store. Outcome capture/import and operational monitoring are missing. Containerization does not solve absent data, identity, labels, corpus governance or recovery. |

The public baseline is a **proxy**, not field evidence: histogram gradient
boosting reports average precision 0.583 and sensitivity 0.344 at a 0.5 cutoff,
with positive prevalence 0.390, under five row-stratified folds. The source has
no site, timestamps, units, methods or target-adjudication record; it cannot
establish site transfer, incident detection or operator improvement. The
readiness and baseline reports are in
`~/Desktop/HydroShield-data/data/reports/water_quality/`.
[`water_quality.py`](../src/hydroshield/water_quality.py) implements the analysis. Thresholds for a real
workflow must instead be fixed using development data and an operator-approved
review budget.

## Current API endpoints and limits

The [API map](ARCHITECTURE.md) distinguishes the public synthetic `POST /api/demo` actions from loopback `/v1` contracts. The hosted client has no private retrieval or serving access. Local release checks guard case evaluation, evidence, vision and review. A hosted suggestion can only choose among permitted evidence items.

## Thesis and test design

0. **Advance public evidence and bounded customer discovery in parallel.** Resolve permissible dataset and
   checkpoint terms and pretraining/test overlap; freeze an independent test
   protocol, train a baseline and candidate, and report reproducibility,
   uncertainty and failure slices. When source sequence groups are unknown,
   use an independently sourced test. Report the waterline in image space;
   physical height needs camera calibration. In parallel, interview a named
   executive role about a recent research decision without requesting records.
   The research-only versus commercial-compatible licensing choice remains open.
1. **Freeze one primary question with the advisor and, when appropriate, operator.**
   For the current product claim, compare review/acknowledgement outcomes against a defined
   baseline while keeping false reviews within an agreed eligible-station-day
   budget. Specify target population, unit of analysis and what evidence would
   falsify the claim. Vision is an optional secondary experiment.
2. **Only after a real entity expresses interest, seek bounded authorization and a native sample.**
   We need the source inventory, dictionaries, exact scope, units, time zones, event and station
   identifiers, quality flags, policy revisions and outcome records. Record
   approved compute, retention and sharing; never infer permission from public
   availability.
3. **Audit and freeze the protocol before training.** Preserve and hash raw
   files; separate source tables; document conversions and quarantine. Define
   event onset, operator acknowledgement, episodes, misses, expected
   station-days, exclusions and workload budget. Record missing outcomes rather
   than dropping them. Lock site/event/time groups and leakage checks.
4. **Freeze the security and RAG evidence contract.** Approve the NIST CSF
   current/target profile and named risk/data/system owners. Before retrieval,
   version the approved policy corpus and ground truth; test authenticated
   ingestion, scope, dates, supersession, injection, citations, actions,
   revocation, clean rebuild and deterministic outage fallback.
5. **Replay before model complexity.** Compare a frozen rule or existing
   workflow to one simple baseline, then report event recall/precision, false
   episodes per eligible station-day, missed cases, coverage, counts, and
   site/season/failure slices. Tune only on development data; evaluate the
   locked test once with uncertainty where the number of independent groups
   allows it.
6. **Separate shadow evaluation from human outcome evidence.** A replay or
   silent shadow run can test evidence assembly, simulated detection timing and
   review volume, but cannot measure faster human acknowledgement unless
   operators actually receive and acknowledge cases under a defined, authorized
   study. Use a bounded operator experiment or prospective pilot with a
   comparable baseline, and report confounding and missing acknowledgements.
7. **Prove local service feasibility.** Replace optional/shared access with
   deny-by-default identity and roles, then run the whole path on the named 8 GB
   Mac at a declared station, corpus and concurrency load. Report latency,
   errors, queue depth, RSS and swap; exercise backup/restore, incident response
   and manual fallback with measured RTO/RPO.
8. **Decide on target-camera vision only after it has a role.** The earlier
   public benchmark is a separate research experiment. If a later operator
   study shows a plausible routing benefit, acquire authorized target-camera
   sequences and reviewed masks, freeze grouped splits, compare with and
   without camera context, and proceed only if the result warrants it.
   A Boundary F1 of 0.82 is a proposed gate, not an observed result.
9. **If target access does not materialize**, agree with the advisor on a
   narrower offline feasibility thesis with its actual available data and claim
   ceiling. Do not present a public proxy or synthetic replay as utility impact.

## Hugging Face and Docker sequence

Our suggested order is: resolve public dataset and checkpoint terms → freeze
a public independent test → train and reproduce a public baseline and candidate
→ optionally publish appropriately licensed public artifacts with provenance
and a model card → only then seek authorized target data → target holdout and
failure review → target artifact and checksum review → ONNX parity and
target-device measurement → container/service packaging and a controlled pilot. A private repository holding target-derived artifacts can be
used only if the data owner permits the destination and artifacts; a private
setting does not itself grant permission to export training-derived materials.
Keep the source revision, model card, intended use, limitations, split and
metrics, manifest hash, preprocessing/configuration, license and environment
with the candidate. Prefer safe weight formats and avoid loading untrusted pickle
artifacts. See Hugging Face's [repository visibility](https://huggingface.co/docs/hub/repositories-settings)
and [pickle security](https://huggingface.co/docs/hub/security-pickle) guidance.

Delaying Docker until the model and its runtime contract are understood is
reasonable. A small, uncontainerized API smoke test can still happen earlier to
check integration. Packaging must not postpone reproducibility or, after the
public benchmark, necessary target authorization and outcome collection. Hub
storage is not proof of model performance, and container packaging is not
validation.

## Core public satellite context and foundation-model boundary

ADR-005 makes public satellite context core to the thesis ablation, while
keeping it outside contamination confirmation and the primary trigger. The
repository now fixture-tests precipitation accumulation with coverage counts,
NDWI/MNDWI, quality-masked water fraction, robust anomaly, baseline change and
cross-sensor disagreement. This is engineering evidence, not a result on a real
scene.

The [Blumenau receipt](../configs/public_satellite_context.json) records Sentinel-1 and Sentinel-2 context and 48 half-hour GPM IMERG slices for one native grid cell on 9 September 2023 UTC. This cannot establish station rainfall or a utility event. Independent event reference labels, alignment, calibration and an evaluation of operator routing remain open. The [Sen1Floods11 comparison](SATELLITE_EVALUATION.md) separately measures open water.

Sentinel-2 Level-2A reduces atmospheric-correction work but does not remove
cloud masking, co-registration, resampling, CRS, missingness or provenance.
Sentinel-1 adds cloud-robust radar context but requires a declared backscatter,
terrain-correction and speckle policy. GPM IMERG supplies gridded precipitation,
not a station truth or contamination label. Satellite foundation-model training,
global tiling and raw imagery at the edge remain deferred. The project rejects
unmeasured claims that preprocessing is “10x harder,” “80% extra work,” or
necessarily requires tiling the Earth.
