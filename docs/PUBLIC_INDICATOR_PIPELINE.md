# Public evidence to indicators

HydroShield helps an executive or study reviewer decide which evidence needs independent review. An intake pilot would address a separate question for treatment operators and shift supervisors. It would measure how long it takes to acknowledge a verified change in raw-water turbidity and how many unnecessary reviews each workflow creates.

## Latest comparison

Open **Indicators → Turbidity replay** in the dashboard (`outputs/HydroShield-product-demo.html`). The second-station evaluation (`outputs/Station-replay/README.md`) holds the Empire models fixed and tests them on 13,572 approved Hackberry Bay observations. Of 310 reachable rises, LoRA found 39 at 30 minutes and 69 at two hours. Current FNU found 41 and 73. Neither horizon met the criteria for another trial. The local reader shows recent public data separately and never calls a model. [External protocol](ADR-016-EXTERNAL-RISE-REPLAY.md) · [Current build](INTAKE_REHEARSAL.md#build-and-inspect-the-product)

The daily selections above use different review counts. In **Indicators → Review timing**, the default **Equal reviews each month** gives 146 reviews per method at 30 minutes and 137 at two hours. LoRA detected 36 and 68 rises versus 41 and 70 for current FNU. A simulated 30-minute delay leaves zero early warnings in the short window. At two hours it leaves 35 versus 31, with 66 versus 64 false reviews. The [v5 packet](../tests/fixtures/public/HydroShield-public-study-v5.json) includes this timing comparison (`outputs/Station-replay/delay/README.md`) and a separate upstream study (`outputs/Station-replay/upstream/README.md`). Reproduce v4 and v5 (`outputs/Station-replay/README.md`)

The earlier Empire Waterway study used two supervised USGS models trained to detect the first crossing from below or at a research cutoff. At one simulated review per UTC day per horizon, LoRA detected 8 and 18 of 63 reachable crossings. The current reading found 9 and 20. Deploy neither model. Decision, uncertainty and commands (`outputs/HydroShield-rise-study.md`) · [Study plan](ADR-015-USGS-RISE-STUDY.md)

## Rebuild the version 2 parent study

Use the research environment in `~/Desktop/HydroShield`. One command rebuilds the rainfall, field and radar results, trains three supervised networks and rank-2 LoRA adapters, reloads them, exports and verifies ONNX scores, and tests the OpenRouter advisory with a local fixture. The new directory contains all nine model artifacts and `indicators.json`. Pick a fresh run directory each time. The shipped dashboard (`outputs/HydroShield-product-demo.html`) and the [pinned version 2 parent](../tests/fixtures/public/HydroShield-public-study.json) show the offline decision. A second fit matched all nine model files byte for byte on this machine.

```sh
cd "$HOME/Desktop/HydroShield"
export PYTHONPATH=src:. HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export OMP_NUM_THREADS=2 VECLIB_MAXIMUM_THREADS=2
study_data="$HOME/Desktop/HydroShield-data"
study_work=$(mktemp -d)
.venv/bin/python -m hydroshield.cli.public_indicators \
  --data-root "$study_data" --openrouter-fixture --rebuild-study "$study_work/study"
```

To reproduce the stored study's scores without fitting, use the frozen files in `HydroShield-data/models/public-indicator-study-v1`. Set `--at` to another complete forecast origin from the later period to inspect an archived reading. The last command replays the transfer test in Louisiana from the archived, approved USGS records.

```sh
.venv/bin/python -m hydroshield.cli.replay_public_onnx \
  --data-root "$study_data" --at 2025-03-12T08:40:00 --output "$study_work/onnx.json"
.venv/bin/python -m hydroshield.evaluation.usgs_buoy_transfer \
  --data-root "$study_data" --output "$study_work/usgs.json"
```

Open **Indicators → Overview → Public research indicators** for the evidence cards. Expand **Earlier Queensland and Lake Erie models** and the comparison under the Lake Erie scores to see the effect of equal workloads. Select **Inspect rainfall, imagery and flood results** to see 48 half-hour rates, the three imagery-study scores and paired results by flood event. [Build and serve](INTAKE_REHEARSAL.md#build-and-inspect-the-product)

## What 10,000 examples can tell us

The Queensland series has **68,158 rows**. The older 30,894-row copy overlaps the official source. Queensland lists identical bytes under two site names. Count this archive once. Its printed times carry no UTC offset. Both listings carry a CC BY 4.0 licence. The table reports derived forecasts on Queensland Government data. [Colmslie](https://www.data.qld.gov.au/dataset/brisbane-river-colmslie-site-water-quality-monitoring-buoy/resource/0ec4dacc-8e78-4c2a-aa70-d7865ec098e2) · [Pumicestone](https://www.data.qld.gov.au/dataset/wq-monitoring-pumicestone-passage/resource/37376629-2eb0-40bf-9509-069edcfb866c) · Archive reconciliation (`outputs/Brisbane-intake-pilot-readiness.md`)

The task is to rank future readings that exceed **9.98515 FNU**, the base-period 95th percentile. Base fitting runs from December 2023 through June 2024. Adaptation runs from July through October 2024. The test spans November 2024 to 12 March 2025. Every example uses 13 consecutive 10-minute observations through its origin and requires an observed endpoint in the same partition. The pipeline removes all repeated timestamps, missing values and ineligible readings. Inputs are the log of one plus current FNU and its changes over 30 and 120 minutes. Code 1020 is a source filter. The original week-long dry run used a different threshold and duplicate policy.

| Lead time | Base windows | LoRA windows | Test windows | LoRA average precision | Current reading baseline | Rises detected at 0.50 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 minutes | 20,893 | 14,770 | 11,573 | 86.33% | 87.43% | 18/401 |
| 2 hours | 20,838 | 14,749 | 11,479 | 58.85% | 58.90% | 8/1,026 |

Both tasks reuse one archive and overlapping histories. A rise means the current reading is at or below the cutoff and the endpoint exceeds it. One episode can contribute multiple windows. A simple persistence forecast uses the current reading as its forecast, so it catches zero new rises. Most of the apparent performance comes from predicting continued high values. The second check used 506 common origins on 102 dates at least 250 minutes apart. LoRA identified **0 of 11** new rises at 30 minutes and **1 of 44** at two hours. These separated windows still share one sensor history. ONNX replay and disjoint-window diagnostic (`outputs/HydroShield-public-onnx-replay.json`)

**External check.** The 2024 USGS Empire Waterway estuary series in Louisiana has 16,281 approved observations, with 1,287 missing half-hour slots across 196 gaps. The archived records were updated after 2024, so their availability at the original forecast time is unverified. Five consecutive native half-hours cover the same feature lags. We applied the Queensland models and cutoff unchanged. LoRA captured **4/283** new rises at 30 minutes and **16/531** at two hours. Persistence ranked the endpoints higher at both horizons. Excluding revised records preserved this result. The 30-minute average precision of 99.64% reflects many high readings already in progress. Instrument, clock and location differences limit transfer. [USGS site](https://waterdata.usgs.gov/monitoring-location/USGS-07380260/) · External evaluation (`outputs/HydroShield-usgs-transfer.json`)

## Lake Erie field transfer

The lab target is extracted chlorophyll-a above 20.055 µg/L. This research cutoff comes from 18 image-paired development assays through 2020. Three field inputs feed the network, in order of turbidity (NTU), temperature (°C) and dissolved oxygen (mg/L). The 2018–19 base used 198 complete samples. The 2020 adapter used 81. The forward test used 67 complete samples from WE6 and WE9 in 2021–22 after excluding every date in the previous imagery evaluation. Forty-two exceeded the cutoff. Time of lab reporting is unknown. The source archive was previously inspected, so this is a retrospective analysis.

| Approach | Average precision | Higher samples identified at 0.50 | At 19 reviews | At 35 reviews |
| --- | ---: | ---: | ---: | ---: |
| Frozen base | 76.8% | 23/42 in 31 reviews | 12 | 26 |
| Rank-2 LoRA | 86.1% | 27/42 in 35 reviews | 18 | 27 |
| Logistic regression | 87.2% | 17/42 in 19 reviews | 17 | 32 |

The matched workloads are secondary diagnostics. LoRA's paired 95% interval against logistic regression runs from −15.2 to +11.4 percentage points across resampled visit dates. The evidence supports keeping logistic regression as the benchmark. These are rankings of archived lab outcomes. An actual reduction in review time needs human outcomes.

All three supervised tasks use a 3–16–16–1 neural network. Only the 64 parameters of the hidden-layer adapter update in the second phase. Normalization uses the base samples. Training checks finite loss and nonzero gradients, verifies the reloaded weights, and compares classifications after ONNX export. Replaying the graphs matched all 23,119 threshold decisions. The networks were trained on 13 December 2026. The most recent Queensland readings are from March 2025 and the Lake Erie outcomes end in 2022. [Full study](../tests/fixtures/public/HydroShield-public-study.json)

## What feeds the cards

| Lane | Method | Result and limit |
| --- | --- | --- |
| NASA IMERG and municipal stage | Deterministic aggregation of one native 0.1° cell, paired by local day with the municipal register | 69.225 mm across 48/48 half-hours on 12 October 2023 in Blumenau. The register records 10.76 m river stage without a peak timestamp. The retained catalogues lack same-day imagery and an independent event extent. [NASA IMERG](https://gpm.nasa.gov/data/directory) |
| Western Lake Erie water quality | Supervised logistic classification of sampled chlorophyll-a against a development-derived research cutoff. The comparison adds quality-screened Sentinel-2 features to the field baseline. | 67.3% average precision with imagery on 16 samples at two reserved stations. Field-only scored 57.8% and the constant-score baseline 68.8%. The paired interval crosses zero. |
| GEOID-Flood v1.1 | Fixed Sentinel-1 pre/post VH thresholds scored against independent reference masks. The frozen thresholds are the baseline for later model work. | 25.8% event-mean floodwater IoU across eight activations and 32 tiles. Pre/post separation spans seasonal changes in the longest pairs. |
| SmolLM2-135M-Instruct with rank-8 LoRA | Supervised fine-tuning on 66 observation wording examples. The fixed challenge compares the base model, saved adapter and typed variable-name rule. | 8/16 supported prompts correct with valid JSON. The adapter assigned a category to 6/8 out-of-scope prompts. Training completion date was unrecorded. Keep this adapter in research. [Wording audit](../tests/fixtures/public/HydroShield-formatter-wording-audit.json) |

Each card carries a receipt SHA-256. The source dates and geometries are independent, so a combined prediction needs a separately collected matched cohort. No unsupervised classifier is used in these three indicator lanes. The camera SegFormer work is a separate supervised pixel-label task. Its training, ONNX parity, external evaluation and release gates are in the [camera runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md).

## Decision and contracts

The new `public-indicators` A2A skill returns the pinned offline report at the local authenticated review endpoint. The service reads the packet and rechecks its hash on every request. Versions 1 through 4 remain supported. Substituting an advisory fixture or a modified packet returns HTTP 503. [A2A contract and official SDK test](A2A_AGENT_CONTRACT.md)

Typed Python fixes `REQUEST_INDEPENDENT_REVIEW`. OpenRouter may choose one of four review priorities. Its input consists of a digest and fixed gap codes only. The full study uses the local default. The fixture selected the buoy source issue and preserved the review gate. Run the fixture with the command below. The separately reviewed remote trial uses the same command with `--approved-live-trial` and a server process key. Keep fixture and remote measurements distinct. Fixture result (`outputs/Station-replay/HydroShield-v5-focus-fixture.json`) · [Routing policy](ADR-013-ADVISORY-PROVIDERS-AND-TRAINING-GATES.md)

```sh
.venv/bin/python -m hydroshield.cli.review_public_study --study outputs/HydroShield-public-study-v5.json --output "$study_work/focus.json"
```

The existing edge lock covers **9 direct requirements and 51 hash-locked declarations across platforms**. Each tested Linux edge profile (`outputs/EDGE_DEPENDENCY_LOCK_QA_2026-12-10.json`) installed **49 packages**. This indicator path adds **0** dependencies. Rise model training uses local rank-2 LoRA layers in PyTorch. The frozen station replay uses ONNX Runtime. PEFT and Transformers support the separate observation formatter. [Runtime build and dependencies](INTAKE_REHEARSAL.md#build-and-inspect-the-product)

## Gaps and release criteria

Times are work estimates after inputs and owners are available. Use elapsed time, source coverage, accuracy against independent labels, and review workload as separate measures.

| Priority and gap | Resources and timing | Measurable exit criterion |
| --- | --- | --- |
| P0 · Forecasts rarely identify a new rise | Data owner, analyst and study lead. Estimate 2–5 days to confirm site identity and freeze a new evaluation plan. | Resolve the duplicate catalogue entry and verify sensor timing. Define a rise-specific target, operator capacity and an acceptable miss rate before fitting. Require improved detection at matched workload on a fresh station and period. |
| P0 · Missing matched Brisbane operational evidence | Seqwater records owner plus study operator and independent adjudicator. Setup estimate 1–2 days after records and approvals arrive. | Validate all six inputs for Mt Crosby East Bank, 29 Jan–4 Feb 2024. Reconcile the reading and event clocks, rule revision, acknowledgement completeness, routine-day denominator and review links before calculating the matched result. Target at least 25% lower median acknowledgement delay with preserved coverage and no increase in missed events or false reviews. Comparison protocol (`outputs/Mt-Crosby-matched-workflow-benchmark.md`) |
| P0 · Camera training authority and grouped leakage | A named reviewer for 22 duplicate groups, approved GPU session and data owner. Allow 1–2 days after decisions and refreeze. | Verify exact project, data and authorization hashes in CUDA. Pass finite nonzero gradients and water IoU ≥0.95 on the ten-image overfit first. Select on the grouped calibration split and lock the artifact before test scoring and ONNX parity. [Duplicate review](MASTR1325_DUPLICATE_REVIEW_GATE.md) |
| P1 · Event extent and imagery gain | A regional imagery analyst, a separate event-reference curator and an independent water-quality reviewer. Budget 1–2 weeks for feasibility and cohort design. | Obtain at least one same-window image and independent extent reference for the Blumenau case, then pre-register grouped event metrics. Add prospective positive and negative samples at independent Lake Erie stations and compare paired average precision against the field and prevalence baselines. A single source or event cannot establish deployment validity. |
| P1 · Scope leakage in the LoRA adapter | ML engineer, domain annotator and held-out source reviewer. Estimate 2–4 days once labels are available. | Pre-register source and wording group splits, malformed and out-of-scope cases, and a typed abstaining baseline. Require zero false acceptance on the agreed invalid-scope gate and keep the adapter on hold if it fails to improve the paired supported-prompt result. |
| P1 · Advisory and UI release value | Executive research reviewer and privacy owner. Scope 1–2 days for a pilot after live route approval. | Independently adjudicate the required focus on a frozen set. Measure agreement, fallback, p50/p95 and cost against the local default. Require zero altered gates or unapproved payloads. Check desktop and mobile, keyboard navigation and source/limit visibility before an alpha review. |

Verification checks pin integrity, scope, types, negative routes, local fallback, and bundle reproducibility. Validation requires an independent event label, water-quality sample, or authenticated operator outcome for the claimed task. Load, stress and endurance for the existing edge profile are documented separately. User acceptance and beta require a named owner and comparable field evidence. [Readiness walkthrough](DATA_MODEL_SERVICE_READINESS.md)

For presentation, use a directly labelled time series for rainfall or turbidity with true elapsed time and physical units. Use grouped dot plots with the paired interval for water-quality model comparisons and per-event dot plots for flood IoU. Keep points below and above the plotted reference visible, and report the sample denominators next to the values. Existing chart options and source receipts (`outputs/HydroShield-chart-options/README.md`)
