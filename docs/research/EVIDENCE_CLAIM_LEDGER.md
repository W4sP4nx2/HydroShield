# HydroShield thesis evidence and claim ledger

**Optical evidence · 14 December 2026.** The [published counts](../../tests/fixtures/optical/chips.csv) support [one US event comparison](../SATELLITE_EVALUATION.md). They cannot support operational claims about Brazilian intake water or generalization to other events.

Status: canonical evidence vocabulary, 2026-11-30  
Scope: evidence available to the local repository and thesis packet

## The finding

The repository contains real implementation evidence, but not the evidence
needed to say that the target model works or that HydroShield improves a utility
workflow. Existing data-audit charts measure a public proxy. Existing lifecycle
figures describe intended architecture. Neither is target-site validation.

The thesis therefore uses four non-interchangeable labels:

| Label | Minimum evidence | Claim ceiling |
| --- | --- | --- |
| Implemented and fixture-tested | Code plus a current deterministic test receipt | Declared behavior works on the exercised fixtures and failure paths |
| Exploratory proxy result | Versioned public data, reproducible audit and measured result | Pipeline learning only when the target population, unit or provenance differs |
| Target-site validated | Authorized target data, frozen independent groups, untouched evaluation and revision-bound result | Technical performance for the declared site, period and protocol only |
| Field effect measured | Preregistered baseline and authorized shadow-pilot outcomes with complete denominators | Workflow effect for the observed pilot; broader causal claims still require an action/outcome chain |

“Implemented” must never stand alone in the thesis. It is followed by the
evidence level and the claim ceiling.

## What is evidenced now

The local suite exercises source contracts, mathematical checks, split leakage,
case gates, API behavior, scoped retrieval, formatter rejection, model utilities,
segmentation metrics, parity logic, notebook contracts and readiness gates. The
[archived test receipt](evidence/implementation_test_receipt.public.json)
records the run on 2 December 2026. The public copy removes the local
interpreter path and retains the digest of the source receipt. Run the test
suite again to assess the current source.
Passing this suite proves fixture-tested behavior, not real-source meaning or
model performance.

The optional agentic review path is also fixture-tested: aggregate Gemini
packets reject forbidden fields and approval actions, while the provider-neutral
workflow binds review events to one candidate revision, evidence-manifest hash
and tool policy. This proves contract behavior only. It does not prove that a
live agent is useful, factually correct, independent or safe with operational
records.

The Water Potability audit is a measured exploratory proxy: 3,276 rows, five
row-stratified folds, histogram-gradient-boosting average precision 0.5831,
ROC-AUC 0.6629, balanced accuracy 0.6074 and sensitivity 0.3435 at the recorded
cutoff. The same file lacks site, time, units, methods, group identity and target
adjudication. Those scores cannot show geographic transfer, incident detection,
contamination detection or operator benefit.

The satellite branch now has a bounded pipeline-execution result, not a product
result. Real Sentinel-1 RTC and Sentinel-2 L2A windows were pinned, clipped,
aligned, hashed and summarized for `itajai_blumenau_research_aoi_v1`; 48 GPM
CMR granule records were pinned without pixel retrieval. NDWI/MNDWI values and
quality denominators therefore prove that the real Sentinel code path executes.
They do not validate the exploratory thresholds, establish a flood event, or
show operator value.

## What is not evidenced

No private or permissioned utility data have been used for model training, and
no accepted target-utility authorization or native schema sample is available
to this thesis packet. There is no target manifest, replay registry, trained
target candidate, untouched grouped target result, calibration artifact, ONNX
candidate receipt, approved policy corpus, retrieval ground truth, whole-path
8 GB Mac benchmark, recovery exercise, shadow-pilot baseline or operator outcome
table.

The controlled public-satellite receipt supplies one named AOI/window and real
Sentinel manifest. Missing satellite evidence is now GPM pixel access and
accumulation, independent scene/alignment review, calibrated optical/radar
thresholds, event ground truth, and the satellite-hidden versus
satellite-shown ablation result.

This is the central argument, not a footnote: **the project can apply and test
its contracts before target data, but it cannot apply the product to a utility
or claim that the model works.** Synthetic fixtures answer “does the plumbing
behave as specified?” Public proxy analysis answers “can we execute an
exploratory data pipeline?” Only authorized target evidence can answer “does
this detector and workflow work here?” Public data do not become private target
evidence because a model was fitted to them.

## Current release decision

| Gate | Current evidence | Decision |
| --- | --- | --- |
| Authority and target data | Public proxy only | Research plumbing only |
| Outcome protocol and replay | Metric code and fixtures | No effectiveness claim |
| Public satellite context | Bounded real Sentinel receipt; GPM metadata only; thresholds and ablation unvalidated | No satellite-performance or operator-value claim |
| Detector and target holdout | Model/evaluation code only | No model-working claim |
| RAG and security | Exact-scope and rejection tests; no approved corpus/evaluation | RAG disabled for pilot |
| Optional agent review | Aggregate no-tools adapter and revision-bound trajectory tests; no live adoption replay | Disabled by default; no added authority or value claim |
| Edge capacity and recovery | Architecture targets only | No deployment claim |
| Shadow-pilot outcomes | No field records | No climate-impact claim |

The machine-readable source for these labels and gates is
[`thesis_evidence.yaml`](../../configs/thesis_evidence.yaml). The figures are
generated from this contract, the implementation receipt and the versioned
public-data reports by [`build_analysis_figures.py`](build_analysis_figures.py).

## Next evidence, in order

1. Obtain an Earthdata-authorized GPM subset and independently review the
   existing Sentinel scene, alignment and quality receipt.
2. Interview a named executive role about one recent decision and current workaround without requesting records.
3. If a real entity expresses interest, obtain written authority and a bounded native schema sample with dictionaries.
4. Freeze source meaning, anomaly onset, acknowledgement, episode, eligible
   station-day, baseline, exclusions and groups.
5. Run the deterministic replay and record disagreements, misses and coverage.
6. Train only if the authorized data and research question justify a model;
   preserve an untouched grouped target evaluation.
7. Build and test the approved SOP corpus separately from model training.
8. Run the satellite-hidden versus satellite-shown routing ablation.
9. Benchmark the whole service and recovery path on the named 8 GB Mac.
10. Run a bounded paired operator study only after every preceding gate passes.
