# HydroShield on a Mac

The [local replay](../src/hydroshield/pipelines/local_review.py) processes
three public samples, retrieves a synthetic procedure and saves a human
review page. It runs separately from the signed FastAPI exercise (`outputs/Local-review/README.md`),
which checks API roles and review readback using synthetic station inputs.

## Inspect the completed run

Open the local file
`~/Desktop/HydroShield-data/data/evidence/local-review-2026-12-13-v3/review.html`.
Keep the PNGs and `evidence.json` beside it. The page works with the model
server stopped. It loads no external scripts, fonts or images.

1. Compare the three USGS readings with the baseline and the normal control.
2. Inspect all three eligible excerpts. The selected words and citation must
   match one excerpt. The procedures are synthetic and carry no utility authority.
3. Check the original images, excluded pixels, water masks and comparisons.
   Keep the independent samples separate when recording your finding.
4. Download a local review note. The JSON binds the finding to the receipt's
   SHA-256. This does not sign, acknowledge or approve an operational case.

## What ran on 13 December 2026

| Source | Observed result | Limit |
| --- | --- | --- |
| USGS 07380260, Louisiana | 42.1, 23.1 and 53.8 FNU on 27 June 2023. The first and third crossed the example rule. | The replay deliberately selects one triggered and one normal window. The historical arrival time is unknown. |
| ROSEBUD SD frame 001, Sugar Creek, 30 September 2021 | Published SegFormer-B0 water IoU 0.984, boundary F1 0.772. | One diagnostic frame cannot estimate camera performance. |
| Copernicus Sentinel-2 L2A, Blumenau, 7 October 2026 | 767,052 of 5,614,197 RGB pixels passed the aligned quality mask. | Only 13.7% usable. No scene-wide estimate or independent local accuracy. The 5 October scene was obscured. |
| MiniLM and embedded Qdrant | Five indexed fixture procedures, three eligible matches. The expired procedure and the other basin stayed out. | A 384-dimensional cosine index ranks only eligible chunks. It stores no raw camera, sensor or satellite data. |
| Ollama Qwen 3.5 4B | The local model selected the exact text of `CHECK@v1#chunk-0000`. Its citation and wording passed. | The response is constrained extraction. The normal window skipped search and generation. No model decides the outcome. |

The public samples have different locations and dates. A simulated case clock
lets the typed case engine exercise three input contracts. The original sensor
rows and real acquisition metadata remain in the receipt. Camera status stays
pending and only satellite coverage enters the case. A matching station,
time and release would be required for a utility study.

The final replay took 23.4 seconds in one run, including 6.0 seconds reported
by Ollama. The first combined run timed out with only the cited evidence
available. The runner now releases the vision and embedding worker before
starting local generation. These timings are examples, not a latency guarantee.

## Compare the methods on identical pixels

Ten of twelve FloodPlanet Sentinel-2 chips passed the 50% coverage rule.
Seventeen additional pixels lacked a required band. All four methods use
the same 918,825 valid labelled pixels. IoU is pooled by pixel. Boundary
F1 is averaged over eligible chips at a tolerance of three pixels.
The faint-edge column is recall on 43,727 low-contrast reference edge pixels.

| Method | Bolivia IoU | Ghana IoU | Pooled IoU | Boundary F1 | Faint-edge recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| MNDWI | 0.246 | 0.597 | 0.489 | 0.259 | 0.256 |
| OmniWaterMask v2 network | 0.042 | 0.501 | 0.415 | 0.180 | 0.155 |
| NDWI | 0.105 | 0.234 | 0.203 | 0.079 | 0.048 |
| SegFormer-B0 ADE20K | 0.050 | 0.155 | 0.129 | 0.084 | 0.069 |

Keep MNDWI as the baseline for new optical experiments. Its own result in
Bolivia shows why an aggregate score is insufficient. OmniWaterMask uses
RGB and near-infrared bands. Only the published neural network was tested.
The October Blumenau RGB composite has no matching near-infrared file in
the local snapshot. SegFormer used its original 150-class weights and the
existing natural-water class mapping. No checkpoint was trained or promoted.
See the [experiment protocol](ADR-017-LOCAL-MULTISOURCE-REPLAY.md),
[research sources](research/RESEARCH_SOURCES.md#local-multimodal-replay-and-geographical-transfer)
and published network comparison (`outputs/Sentinel-test/README.md`).

## Repeat locally

Use this Mac's existing Python 3.12 environment and cached weights.
The two terminal commands below use a dedicated loopback port.
No API keys, cloud provider, package installation or model pull is needed.

In the first terminal, start the local-only Ollama process.

```sh
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11489 OLLAMA_NUM_PARALLEL=1 \
  OLLAMA_MAX_LOADED_MODELS=1 OLLAMA_CONTEXT_LENGTH=2048 ollama serve
```

In a second terminal, run the pipeline and the independent receipt check.

```sh
cd "$HOME/Desktop/HydroShield"
umask 077
export HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TRANSFORMERS_OFFLINE=1
export PROJ_NETWORK=OFF TOKENIZERS_PARALLELISM=false
out="$HOME/Desktop/HydroShield-data/data/evidence/local-review-$(date +%Y%m%d-%H%M%S)"
.venv/bin/python -m hydroshield.pipelines.local_review --out "$out" &&
  .venv/bin/python tests/verify_local_review.py "$out"
```

Stop the dedicated server with Control-C. The case and index remain on disk.
The runner refuses to overwrite a previous directory. If the server fails,
the report retains available evidence, records the failure and exits nonzero.
If a source hash or model contract fails, the run stops. Do not interpret
partial files as a completed run. The verifier checks a successful run only.

The [sample loader](../src/hydroshield/pipelines/local_cases.py) and
[optical evaluation](../src/hydroshield/evaluation/local_optical.py)
specify the public inputs. The runner requires the local MiniLM snapshot,
Qwen digest, both original and exported NVIDIA reference files and the
OmniWaterMask v2 safetensors file. Google SDK, ADK, LangChain and LangGraph
are outside the runtime. The signed utility deployment remains separate.

## Before scaling to new regions

The [Cornell pond study](https://xiangtaoxu.eeb.cornell.edu/news/2024-12-22-pond-mapping-paper-published.html)
motivates a size-stratified Sentinel-1/2 time series experiment. The
[compact flood model study](https://arxiv.org/abs/2610.34904) motivates
held-out events and comparisons with fixed indices. Neither study supplies
local operational validation.

[Delineate Anything v2](https://arxiv.org/abs/2607.19069) describes
agricultural instances across 61 countries. Those polygons cannot serve as
water labels. [HydroLAKES](https://www.hydrosheds.org/products/hydrolakes)
offers approximately 1.4 million static lake and reservoir outlines for sampling,
with a 10-hectare lower size limit. No audited, date-matched million-shoreline
training set across 60 or more countries is available in this workspace.

For a geographic transfer study, group by country, basin and event before
fitting. Reserve entire regions for testing. Collect small ponds, fragmented
channels, narrow dry gaps and no-water controls independently. Keep disputed
pixels out of training. Score each region, size and contrast group separately.
For merging errors, label each water body with an instance ID and count
two true objects mapped to one predicted component. A binary water IoU or
edge score cannot by itself measure that error. Compare a YOLO instance
model only when this additional target and its labels exist.
