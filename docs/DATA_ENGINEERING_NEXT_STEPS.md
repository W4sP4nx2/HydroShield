# Minimal data-engineering plan for the thesis

Status: controlled next-step plan, 2026-11-27  
Decision: [`ADR-002`](ADR-002-MINIMAL-DATA-ENGINEERING-AND-CLIMATEBENCH.md)  
External request: [`DATA_REQUEST_AND_PILOT_PROTOCOL.md`](DATA_REQUEST_AND_PILOT_PROTOCOL.md)
Full readiness walkthrough: [`THESIS_READINESS_WALKTHROUGH.md`](THESIS_READINESS_WALKTHROUGH.md)
Pipeline boundary: [`ADR-004`](ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md)
Satellite boundary: [`ADR-005`](ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md)

## Goal and stop rule

The data path exists to answer one question: does HydroShield reduce verified
anomaly-onset-to-acknowledgement time while keeping false review cases inside an
operator-approved station-day budget?

Stop or narrow the thesis when authority, source meaning, exact-scope linkage,
outcome definitions, denominator completeness or operator safety cannot be
verified. Do not compensate by adding datasets, imputation or model complexity.

## Mathematical measurement contract

The maths is executable project logic, not a separate thesis appendix. Every
reported value must identify its source table, numerator, denominator,
implementation function, test and decision use.

| Data-engineering question | Equation | Required table | Implemented function | Decision rule |
| --- | --- | --- | --- | --- |
| Did expected records arrive and pass their contracts? | \(M_j=1-\frac{N_{observed}}{N_{expected}}\), \(C_j=1-M_j\), \(V_j=\frac{N_{valid}}{N_{expected}}\) | Expected-observation registry joined to source receipts | `data_quality_rates` | Missing and invalid records remain visible; neither is imputed into a pass |
| Did a dependency group cross splits? | \(L=\sum_g I(|S_g|>1)\) | Frozen group-to-split manifest | `group_split_leakage` plus manifest audit | Training/evaluation release requires \(L=0\) |
| Did a feature distribution shift? | \(PSI=\sum_b(q_b-p_b)\log\frac{q_b+\epsilon}{p_b+\epsilon}\) | Reference and comparison slices using reference-frozen bins | `population_stability_index` | Diagnostic and slice-review trigger only; no universal pass threshold |
| What public rainfall accumulated, with what coverage? | \(P=\sum_t r_t\Delta t_t\), \(C_P=N_{valid}/N_{expected}\) | Pinned GPM time grid and expected-interval registry | `precipitation_accumulation` | Missing intervals remain visible; AOI/window and gap rule freeze before the event comparison |
| What quality-approved surface-water context exists? | \(NDWI=(G-NIR)/(G+NIR)\), \(MNDWI=(G-SWIR)/(G+SWIR)\), \(f_w=N_{water}/N_{valid}\) | Pinned Sentinel assets, aligned grid and quality mask | `ndwi`, `mndwi`, `water_fraction` | Threshold uses development evidence only; insufficient coverage or unresolved radar/optical gap routes to review |
| Is the equation evidence bound to this candidate? | \(G_{math}=I(C_j\ge C_j^{min})I(V_j\ge V_j^{min})I(L=0)\) | Aggregate revision-bound receipt | `build_pretraining_equation_receipt`, `validate_pretraining_equation_receipt` | Digest, revision, derived rates and hard-gate result must all validate; PSI remains diagnostic |
| Is telemetry unusual and persistent? | \(z_t=\frac{x_t-m}{1.4826MAD}\), \(A_r=I(\sum b_{t,r}\ge k_r)\) | Valid station/measurement/time records and frozen rule artifact | `telemetry.evaluate_rules` | Trigger only when the approved persistence rule passes |
| Did acknowledgement time improve? | \(R_{time}=100\frac{\tilde T_{base}-\tilde T_{pilot}}{\tilde T_{base}}\) | Frozen baseline and pilot case tables | `acknowledgement_time_summary`, `acknowledgement_time_comparison` | Report with p90, coverage and missing acknowledgements; never alone |
| Is review burden acceptable? | \(F_{review}=N_{false}/|D_{eligible}|\) | Adjudicated review episodes plus independent eligible station-day registry | `false_reviews_per_station_day` | Compare with the operator-approved budget and retain missed events |
| Does optional vision pass? | \(IoU=TP/(TP+FP+FN)\), \(F1_b=2P_bR_b/(P_b+R_b)\) | Frozen grouped target-camera holdout | segmentation and boundary metric functions | Technical release gate only, not climate impact |
| Do weights or pooled scores hide a failing slice? | \(Recall_g=TP_g/(TP_g+FN_g)\), \(FPR_g=FP_g/(FP_g+TN_g)\), \(\Delta_M=\max_gM_g-\min_gM_g\) | Same frozen holdout with declared site/season/weather/quality groups | `binary_slice_metrics`, `finite_metric_gap` | Report counts, worst group and undefined denominators; freeze ensemble weights on development data |

The authoritative derivations, assumptions and claim limits are in
[`product_thesis_eq.md`](product_thesis_eq.md). The thin executable notebook is
[`notebooks/hydroshield_data_engineering_math.ipynb`](notebooks/hydroshield_data_engineering_math.ipynb).

## Controlled implementation sequence

| Gate | Required input | Minimal output | Current evidence | Pass condition |
| ---: | --- | --- | --- | --- |
| 0. Scope | Product claim and user | Frozen research question, case types and claim ceiling | PRD and tested contracts | Possible-incident triage only; no contamination declaration |
| 1A. Public satellite intake | Named AOI/window and official catalogue/product records | Pinned item/asset manifest, hashes, terms and processing receipt | Bounded real Sentinel-1/2 receipt; 48 GPM records pinned without pixels | Provenance, grid, quality, grouping and event-reference plan are traceable |
| 1. Target authority, after public benchmark | Signed utility scope | Authorization receipt naming sources, users, compute, retention and outputs | Missing | Data owner and required reviews approve the bounded request |
| 2. Discovery | Native schema sample and dictionaries | Source inventory with clocks, units, revisions, identifiers and ownership | Public proxies only | Every requested field has an accountable meaning and source |
| 3. Preserve | Authorized native exports | Immutable raw package, SHA-256 inventory and receipt | Manifest code exists; no target run | Every file is hashed, revisioned and access-controlled |
| 4. Qualify | Raw package and dictionaries | Source audit plus accepted/quarantined rows with reasons | Contract code and fixture tests exist | Scope, time, unit, method, quality and provenance are traceable |
| 5. Canonicalize | Accepted source records | Separate canonical reference tables; no blended source table | Case schemas exist; target adapter missing | Stable IDs and exact-scope joins replay deterministically |
| 6. Freeze outcomes | Operators, incident log and station registry | Onset, acknowledgement, review, miss and eligible station-day registries | Metric schemas exist; target registries missing | Adjudicators agree; missing acknowledgements and days remain visible |
| 7. Replay | Canonical records, policies and expected decisions | Saved normal, trigger, conflict, stale, missing and wrong-scope cases | Fixtures exist; target replay missing | Expected and actual decisions match or discrepancies are adjudicated |
| 8. Evaluate | Replay outputs and frozen denominator | Case table and metric table from the two existing endpoints | Endpoints and tests exist | Numerators, denominators, exclusions and revisions reconcile |
| 9. Visualize | Frozen metric table | Accessible figures with short alternative and long description | Diagram pattern exists; pilot graphs missing | Every plotted value traces to one frozen table row |
| 9A. Satellite ablation | Frozen cases with validated context summaries | Paired context-hidden/context-shown routing and operator table | Missing | Same cases and adjudicators; no contamination claim; confusion and burden visible |
| 10. Optional vision | Operator-valued camera ablation and authorized sequences | Grouped masks, held-out slices, ONNX/parity and Mac report | Utilities exist; target data/model missing | Vision adds workflow value and passes every release gate |
| 11. Shadow pilot | Baseline, workload budget, stop rules and trained operators | Revision-linked thesis result | Missing | Faster review has adequate coverage and acceptable burden |

Gates 1–7 precede processing or training on target utility records. They do
not block public-data training when the public dataset, checkpoint and compute
terms permit it. A GPU cannot repair missing target authority, semantics,
outcomes or an invalid denominator. The choice between research-only and
commercial-compatible public terms remains open.

Gate 1A can proceed with public data on the local Mac and does not require
Kaggle. It still requires terms, provenance and immutable source references.
Passing it cannot satisfy the utility-data, outcome or field-effect gates.

## Minimal external artifact layout

Real utility records stay outside Git in an approved location. The logical
layout is deliberately small:

```text
<approved-root>/<pilot-id>/
├── 00_authority/       signed scope, retention and compute decision
├── 01_raw/             immutable native exports
├── 02_inventory/       source register, dictionaries and SHA-256 manifest
├── 03_quarantine/      rejected records plus machine-readable reasons
├── 04_canonical/       accepted source-specific reference tables
├── 05_protocol/        frozen definitions, groups, denominator and stop rules
├── 06_runs/<run-id>/   revisioned inputs, receipts, cases and metric tables
└── 07_reports/         accessible figures and thesis result
```

The repository stores contracts and examples, never a copy of this tree. Do not
create a feature store, lakehouse or workflow platform until the replay exposes
a concrete need that the layout cannot satisfy.

## Later bounded utility request

Bounded customer discovery may ask a named role about a recent decision and
current workaround now. It must not request records. Only after a real entity
expresses interest and approves written scope may the team seek a small,
native-format schema sample and dictionary from each available source before
requesting full history:

1. station and asset registry;
2. online-sensor and SCADA/historian exports;
3. laboratory results with method, qualifier and chain-of-custody references;
4. incident, acknowledgement, sampling, disposition and outage records;
5. approved SOPs with exact scope and revision history;
6. a station/UTC-day expected-monitoring registry; and
7. climate/hydrology context with source revision and spatial linkage.

The public satellite audit uses one named catchment/source-water AOI and event
window: pin GPM and Sentinel provider/collection/items/assets, processing
revision, geometry, CRS, resolution, quality masks, terms and source hashes.
Do not download a large regional archive before this manifest and question are
frozen.

Camera sequences and masks are conditional. Request them only if an operator
workflow review shows that visible-water context could improve routing.

## ClimateBench v2 review

ClimateBench v2 is a strong benchmark for the different task of probabilistic
climate-model evaluation. It is not the HydroShield benchmark and must not be
listed as target validation. Its useful contribution to this thesis is the
design pattern: entry gates, held-out evidence, leakage declarations,
out-of-distribution tests and a multi-metric scorecard.

HydroShield maps those principles as follows:

| ClimateBench principle | Minimal HydroShield analogue |
| --- | --- |
| Tier I physical admissibility | Authority, schema, scope, time, unit, quality and policy gates |
| Held-out post-2015 observations | Frozen target-site/event/time groups untouched by tuning |
| Tier III out-of-distribution tests | Unseen station, season, event and failure-condition slices |
| Model-card data declaration | Run receipt with source revisions, hashes, groups and exclusions |
| Probabilistic multi-metric scorecard | Acknowledgement distribution, coverage, burden, misses and condition slices |

This is methodological borrowing, not equivalence. ClimateBench's climate
variables, ensembles, CRPS, dates and physical thresholds do not measure
HydroShield's utility outcome.

## Next executable actions

1. Obtain human acceptance or correction of the 22-group duplicate-review
   recommendation. The current conservative manifest already keeps every
   flagged group inside one split, and the ten-image overfit selection contains
   ten distinct singleton groups, so this review does not create a
   capture-independent claim.
2. Upload and verify the newly rebuilt project archive against the unchanged
   data and authorization archive hashes; do not inherit the preceding Colab
   receipt after code changes.
3. Decide the public-data and checkpoint licensing direction; audit source
   provenance, allowed use, duplicate/pretraining overlap and dataset access.
4. Freeze an independent public test protocol and appropriate sequence/site
   groups. If sequence groups cannot be established, use an independently
   sourced holdout; do not substitute a random image split.
5. Establish a simple baseline and a reproducible public waterline model run;
   report pixel-space boundary metrics, hard-negative slices and limitations.
   Camera calibration is required before claiming physical water height.
6. Obtain permitted GPM pixels for the pinned 48-granule window and independently
   review Sentinel alignment, quality masks and event-reference evidence.
7. Only after the public model and benchmark are ready, seek utility permission
   and a native schema sample; run the fail-closed intake before analysis.
8. Preserve and inventory authorized target records; quarantine failures, freeze
   outcomes and independent eligible station-days, and run a target replay.
9. Compare satellite context on the same frozen cases, then generate accessible
   figures from traceable, frozen case and metric tables.
