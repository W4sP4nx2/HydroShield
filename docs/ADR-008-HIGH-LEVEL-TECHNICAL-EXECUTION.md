# ADR-008: high-level technical execution

Status: proposed for thesis review

Date: 2026-11-29

Owner: HydroShield release owner

## Context

HydroShield already has detailed ADRs for data engineering, signed artifact
handoff, satellite context, public vision and remote compute. Reviewers still
need one compact execution view from dataset to operator output. A single large
diagram would hide authority, release and human-decision boundaries.

## Decision

Use eight high-level stages. Stop on a failed authority, contract, evaluation
or release gate.

This ADR describes both the current public-research path and the later
authorised operator path. A stage is not considered complete merely because
code for it exists.

```mermaid
flowchart LR
    accTitle: HydroShield high-level technical execution
    accDescr: Written authority and immutable inventory feed source validation and quarantine. Accepted records become canonical evidence. The smallest justified rule or model is evaluated on grouped evidence and the target runtime. A signed human release is required before a local read-only case reaches a qualified operator. Any failed gate stops the path.

    A["1 Permission + file list"] --> B["2 Check every record"]
    B --> C["3 Clean, standard data"]
    C --> D["4 Rule or small model"]
    D --> E["5 Test accuracy, speed and memory"]
    E --> F{"6 Release approved?"}
    F -->|No| H["HOLD / repair"]
    F -->|Yes| G["7 Create read-only case"]
    G --> O["8 Operator reviews and decides"]
```

**Long description.** Authority, terms, hashes, source dictionaries and groups
define the dataset. Invalid scope, time, unit, method or quality is quarantined.
Accepted evidence is canonicalised without inventing meaning. Transparent rules
come first; a model is added only when target evidence justifies it. Grouped
evaluation, calibration, parity, latency and memory precede a signed release.
The service validates the release and exact scope before presenting a read-only
case. The operator owns acknowledgement and action.

## Current verified implementation status

The following status is taken from the local receipts inspected on
30 November 2026. It supersedes any broader wording that implies the complete
portfolio is already operational.

| Resource | What exists now | What it adds | Current claim ceiling |
| --- | --- | --- | --- |
| NASA GPM IMERG V07 | 48 CMR catalogue records covering the expected half-hourly intervals | Source identity, time coverage and a future precipitation-accumulation input | **Metadata only.** No rainfall pixels, accumulation, gap audit or event comparison exists. |
| Copernicus Sentinel-1 RTC | One VV/VH item clipped to the frozen research AOI and aligned to the analysis grid | Cloud-robust radar backscatter context and a second sensor for later surface-water comparison | One bounded pipeline proof. No reviewed water mask, calibrated threshold, event truth or independent acceptance. |
| Copernicus Sentinel-2 L2A | One item processed into quality-filtered NDWI and MNDWI arrays | Optical surface-water context, valid-pixel coverage and an auditable equation trace | Exploratory thresholds only. No calibrated water-extent accuracy, event attribution or operator-value result. |
| Source manifests, code, tests and receipts | Hash-bound source manifest, cleaning receipt, deterministic functions and tests | Reproducibility, provenance, missing-layer reporting and fail-closed routing | Engineering evidence only; it does not prove utility readiness or climate benefit. |
| MaSTr1325 vision data | 1,325 image/mask pairs, structural audit, visual EDA, duplicate review and an authorised exploratory run contract | A possible supervised water-segmentation learnability experiment | The run has not started; the split is not capture-independent and cannot support target-site generalisation. |

The controlled satellite receipt is
`HydroShield-controlled/satellite/itajai_blumenau_research_aoi_v1/receipts/`
and reports `REAL_SENTINEL_PIXELS_PROCESSED_GPM_METADATA_ONLY`. The external
data library `~/Desktop/hydroshield-data` contains MaSTr1325 and Colab run-state
files; it does **not** currently contain the GPM or Sentinel assets. Treating
that folder as the single source library would therefore be inaccurate.

## Data-library boundary

| Location | Current responsibility | Required correction or guard |
| --- | --- | --- |
| Repository | Schemas, source contracts, code, tests, ADRs and aggregate report examples | Never add large, sensitive or mutable source data. |
| `~/Desktop/hydroshield-data/` | External MaSTr1325 source/audit/bundle plus Colab authorization and status receipts | Add a top-level inventory before calling it a general HydroShield data-source library. Preserve source, derived, receipt and run-state classes separately. |
| `HydroShield-controlled/satellite/...` | Five-megabyte bounded Sentinel assets, derived indices and GPM metadata receipts | This path sits inside the project tree and is not covered by the current `.gitignore`; move it to an approved external controlled root or add an explicit exclusion before any repository is initialised or packaged. Do not silently merge it with MaSTr training data. |

NASA/Copernicus data and MaSTr1325 have different units, labels and purposes.
They meet only at a revisioned evidence case or experiment report; they are not
concatenated into one training table.

## Foundation-model and training status

- HydroShield is not a foundation model.
- The selected vision starting point is the upstream pretrained
  `nvidia/segformer-b0-finetuned-ade-512-512` checkpoint at the pinned revision.
  The receipt authorises a thesis-only exploratory transfer-learning run; it
  does not prove that the checkpoint has been loaded in the current run.
- `TRAINING_STATUS.json` records `training_started: false` and
  `project_bundle_executed_in_colab: false`. No gradient update, ten-image
  overfit receipt, trained weight, calibration result, test result or ONNX
  candidate exists.
- DINOv2, SigLIP and SAM 2 remain proposed offline research components. The
  repository contains pretrained-backbone and SegFormer training code, but no
  real HydroShield teacher extraction, distillation or comparative evaluation
  receipt.
- The edge API has no project ONNX file under `artifacts/models/`; without a
  valid signed release bundle it must remain `NOT_READY`.

## Stage contract

| Depth | Required output | Indicator ceiling |
| --- | --- | --- |
| Data | Manifest, authority receipt, quarantine and canonical tables | Completeness, validity, duplicate/group leakage and missingness |
| Rule or model | Frozen detector, config, grouped evaluation and calibration | Event quality; optional segmentation quality; no impact claim |
| Release | Signed bundle with hashes, scope, policy and runtime profile | Parity, warm p95 latency, RSS and release-gate result |
| Runtime | Case, citations, acknowledgement and disposition receipts | Service reliability and later operator-study inputs |

## Implemented endpoints and their evidence status

| Endpoint | Implemented contract | Current use status |
| --- | --- | --- |
| `GET /health` | Reports process, release and model-file status | Implemented; `NOT_READY` is the correct state without a valid release. |
| `GET /ready` | Succeeds only for a valid signed release bundle | Implemented release gate; no approved operational release is evidenced. |
| `POST /cases/evaluate` | Evaluates exact-scope, release-approved records into a read-only case | Implemented and tested on fixtures; not used with authorised utility records. |
| `POST /metrics/pilot/evaluate` | Computes acknowledgement and false-review summaries without persisting operational data | Implemented and tested on fixtures; no real baseline or pilot call exists. |
| `POST /analyze` | Deprecated release-gated vision/RAG path | Disabled in practice because no approved ONNX model/release exists. |

These endpoints implement contracts; they do not prove that Stages 7–8 have
occurred in the field. The endpoint-to-evidence flow is shown in
[DIAGRAMS Figure 4](../DIAGRAMS.md#figure-4-data-engineering-endpoints-metrics-and-graphs).

## Load-bearing boundaries

- Runtime never imports notebooks, training frameworks or mutable datasets.
- Public data may prove the method, not utility readiness or climate benefit.
- Camera and satellite evidence cannot declare contamination.
- No model, RAG component or agent controls plant equipment or publication.
- Pilot outcomes can start a new revision only through human review.

## Stress-test result

The first likely failure is data authority or meaning, not model accuracy.
Changing the data provider, detector or interface is reversible. Silently
changing source authority, exact scope, signed release, holdout or human
decision ownership is not.

Rejected: one end-to-end notebook, direct checkpoint-to-service copy,
automatic promotion and online retraining.

Required next: independent public-readiness review, written utility authority,
a bounded schema sample, frozen protocol and named release owner.

## Critical gaps in execution order

1. Freeze the event-layer denominator, acceptance rules, case-count rule and
   review protocol; otherwise evidence coverage is not a decision metric.
2. Retrieve authorised GPM pixels and produce accumulation, coverage and gap
   receipts rather than treating catalogue completeness as rainfall evidence.
3. Obtain independent Sentinel scene, alignment, quality-mask and threshold
   review against an explicit event reference.
4. Record a top-level external data inventory and resolve the controlled
   satellite path before any Git or release packaging.
5. Complete current Colab input-hash verification before the ten-image overfit
   gate; do not describe the selected pretrained checkpoint as a trained
   HydroShield model.
6. Test the executive/customer decision problem with a named role. Technical
   receipts alone cannot establish value to a buyer.

## Consequence

Technical teams can drill into ADR-004 through ADR-007 without expanding the
shared architecture beyond eight stages. Technical metrics remain explicitly
separate from the two product outcomes in ADR-009.

Authoritative visual pointers: [Figure H1](../DIAGRAMS.md#figure-h1-high-level-technical-execution),
[Figure H3](../DIAGRAMS.md#figure-h3-current-research-and-future-operator-path),
[Figure H6](../DIAGRAMS.md#figure-h6-feasibility-boundary),
[Figure 4](../DIAGRAMS.md#figure-4-data-engineering-endpoints-metrics-and-graphs)
and [Figure 7](../DIAGRAMS.md#figure-7-core-public-satellite-context-contract).
