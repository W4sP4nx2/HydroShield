# HydroShield research and replay guide

Start with the [satellite comparison](SATELLITE_EVALUATION.md), [camera scores](BASELINE.md) and [citations](../cites/README.md). The [phase review](PROJECT_PHASE_REVIEW.md) defines what each study establishes.

[Project overview](../README.md) · [Camera scores and next steps](BASELINE.md)

Paths in code blocks start at the repository root. Local files under `outputs/` or the sibling data folder are available only in the original workspace. Build the public dashboard before using its local links.

HydroShield is a **water research dashboard**. It compares public sensor forecasts with simpler rules and shows NASA GPM, Copernicus Sentinel and flood evidence separately. It helps reviewers decide where another study is justified. Operational cases in the dashboard are synthetic.

A later, separately authorised study may test one read-only utility workflow at
one site. That future workflow would keep every public-health and operational
decision with qualified people. HydroShield does **not** identify contamination
from satellite imagery, declare drinking-water compliance, diagnose health
effects, recommend treatment or control equipment.

## Test locally from inputs to human review

Open the saved public-sample review form (`outputs/Local-review/public/review.html`) · Repeat with the separately verified Mac model profile (`outputs/Local-review/public/README.md`). This profile uses the Qwen manifest cached for the signed rehearsal. The default replay expects a different revision.

[Replay the public samples on a Mac](LOCAL_REPLAY.md) to compare
SegFormer-B0, OmniWaterMask v2, NDWI and MNDWI, then follow a USGS sensor
finding through local Qdrant and Ollama to an offline review page. The
camera and satellite images come from different places and dates.
[Experiment protocol](ADR-017-LOCAL-MULTISOURCE-REPLAY.md) ·
[Architecture](../DIAGRAMS.md#from-observations-to-human-review-with-local-rag)

Inspect the saved handoff and compare water masks (`outputs/Local-review/open.html`) offline. To run the underlying tests, preserve the current Mac environment. The handoff uses both research and edge dependencies, local MiniLM and Qwen weights, and Ollama. The satellite test needs the geo dependencies. The regression suite needs the test dependencies. Use a separate environment for fresh training installs so a sync cannot remove the working extras. [Dependency profiles](thesis_ops/INDICATOR_RELEASE_CHECKLIST.md#dependencies-and-build-identity)

- Run the local handoff (`outputs/Local-review/README.md`) or inspect the pending item (`outputs/Local-review/pending.json`). Two synthetic readings triggered the case. A synthetic camera frame exercised ONNX. Copernicus data from a different basin stayed separate. MiniLM retrieved the procedure from embedded Qdrant and Ollama formatted it for a human. The temporary server and database are closed.
- Check the Sentinel-2 benchmark (`outputs/Sentinel-test/README.md`) and published model evidence (`outputs/Sentinel-test/SOURCES.md`). Ten eligible chips from two events support an exploratory open-water comparison. The simple MNDWI rule exceeded the pretrained network on both events. This test provides no local intake labels.

## Who HydroShield is for

The first problem to test is whether drinking-water treatment operators spend
too long checking a sustained change in raw-water turbidity. The duty operator
needs the readings, their timestamps and quality, and the plant rule in force
before accepting a case for review. Water-quality analysts verify the evidence.
Shift supervisors need to see which cases are outstanding and how many reviews
the workflow adds.

HydroShield brings that evidence together for human review. The pilot hypothesis
is a 25% reduction in median acknowledgement time while maintaining coverage and
avoiding increases in missed events or unnecessary reviews. A matched study
needs one authorized intake, actual operator records, and independent review
of cases and workload. The current dashboard rehearses the workflow with
synthetic cases. [Product requirements](PRODUCT_REQUIREMENTS.md#2-user-problem-and-job) ·
Mt Crosby comparison and missing records (`outputs/Mt-Crosby-matched-workflow-benchmark.md`)

## Run the dashboard

Open **Indicators → One daily review (`outputs/HydroShield-product-demo.html`)** to compare both forecasts under one shared limit. At 140 reviews each, current turbidity caught 72 two-hour rises with 65 false reviews. LoRA caught 66 with 72 false reviews. Adding upstream level and flow caught one more sudden jump than current turbidity but added ten false reviews. What changed and why (`outputs/Station-replay/shared/README.md`)

Open the offline dashboard (`outputs/HydroShield-product-demo.html`) and select **Indicators → Review timing**. At Hackberry Bay, with equal reviews each month and no simulated delay, LoRA detected 36 rises versus 41 for current turbidity at 30 minutes, and 68 versus 70 at two hours. Select a 30-minute delay to see why the short forecast loses all advance warning. Workload comparison (`outputs/Station-replay/delay/README.md`) · Upstream observations and sudden jumps (`outputs/Station-replay/upstream/README.md`)

Select **Inspect one reading** to open **Turbidity replay**. Choose a station and time, inspect both scores and their triggers, then choose **Reveal outcome**. Keep both supervised LoRA models in research. Results and reproduction (`outputs/Station-replay/README.md`) · [Station selection](ADR-016-EXTERNAL-RISE-REPLAY.md) · [Rainfall, flood and other models](PUBLIC_INDICATOR_PIPELINE.md)

To check the latest public observation separately or use the integrated A2A demo, run the local server.

```sh
cd ~/Desktop/HydroShield
export HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT=outputs/HydroShield-public-study-v5.json
HYDROSHIELD_SHARED_REVIEW_SUMMARY=outputs/Station-replay/shared/summary.json PYTHONPATH=src:. .venv/bin/python -m backend.intake_demo \
  --port 8765 --state tmp/intake-demo.sqlite3 --edge-api
```

In **Technical settings → Agentic actions**, check that the research agent shows **Matches dashboard v5** and **Matches shared study**. [Release checks](thesis_ops/INDICATOR_RELEASE_CHECKLIST.md) · v5 results (`outputs/Station-replay/RELEASE_QA_V5.md`) · [Human alpha walkthrough](thesis_ops/DASHBOARD_ALPHA_UAT.md)

Open [Turbidity replay](http://127.0.0.1:8765/#turbidity) and choose **Check latest turbidity** for the publisher's latest Hackberry Bay reading. The check runs on demand and shows quality and age. The single-reading replay keeps both models on the 2025 archive. One daily review includes a separate 2026 sample.

Open [Pilot results](http://127.0.0.1:8765/#pilot) and choose either
**FRESH-distinct-2 · second reading** replay. The 38 → 26 NTU branch requests
manual verification. The 38 → 34 NTU branch acknowledges a sustained-breach
review. Both branches keep the eight warranted alerts and return
**READY FOR HUMAN REVIEW** on the fixed synthetic cohort. The operator table
shows sample, rule and simulated duty-operator events with linked digests.
[Replay walkthrough](thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md#replay-the-second-reading)

## Desktop workspaces and tech stack

| Layer | Authoritative input and output |
| --- | --- |
| Local dashboard | `~/Desktop/HydroShield` owns the Python 3.12 code, Pydantic contracts, synthetic fixtures and HTML/CSS/JavaScript. The Python evaluator and cohort comparator generate `pilot-receipt.js`. `build_demo` embeds it with the public receipt. FastAPI and Uvicorn serve the bundle on loopback. SQLite stores interactive intake and routing rehearsal state. The second-reading audit is a fixture-backed comparison receipt. |
| Historical satellite context | `~/Desktop/HydroShield-data/satellite/itajai_blumenau_research_aoi_v1` contains the public NASA GPM and Copernicus assets, source manifest and cleaning receipt. The `hydroshield.satellite_receipt` generator validates them and publishes the compact JSON and browser snapshot into `HydroShield`. The browser uses that snapshot. |
| Camera research | `~/Desktop/HydroShield-data/mastr1325/exploratory-bundle`, `colab/` and `models/` hold camera inputs and run artifacts. `HydroShield` owns PyTorch/Transformers training and evaluation for Colab CUDA, ONNX verification and the FastAPI/ONNX Runtime serving contract. The reviewed dataset refreeze is pending. Live operator display requires target-site validation and a signed release. Flood review uses a hand-labeled mask and a simulated abstention. |
| Advisory and orchestration | Typed Python owns pilot and intake decisions. LangGraph and Google ADK have separate research replays. Gemini and OpenRouter serve optional advisory and presentation paths. The local pilot dashboard uses generated receipts without a provider call. |

Run and regenerate the local dashboard from `HydroShield`. Use the data workspace
to regenerate the public satellite projection or to prepare an authorized
camera run. Keep controlled inputs in the data workspace. [Local demo runbook](INTAKE_REHEARSAL.md#run-locally) · [Satellite receipt generation](strategy/HYDROSHIELD_JOURNEY.md) · [Model and release gates](DATA_MODEL_SERVICE_READINESS.md)

## Start here

| Need | Canonical document |
| --- | --- |
| Understand the product and its safety boundary | [Product requirements](PRODUCT_REQUIREMENTS.md) |
| Review customer, buyer, value, partner and viability hypotheses | [Business model canvas](BUSINESS_MODEL_CANVAS.md) |
| Review what is known, unknown and contributed by the thesis | [Thesis research gap](THESIS_RESEARCH_GAP.md) |
| Review future utility, health, Civil Defense and toxicology coordination | [Emergency coordination reference](EMERGENCY_COORDINATION_REFERENCE.md) |
| Build, run and audit the compact MVP | [Technical guide](TECHNICAL_GUIDE.md) |
| Follow the current training and public-evidence workflow | [MVP architecture](MVP_ARCHITECTURE.md) · [Accessible diagrams](../DIAGRAMS.md) |
| Reproduce the NASA, water-quality, flood and LoRA indicators | [Public indicator pipeline](PUBLIC_INDICATOR_PIPELINE.md) |
| Request the minimum target data | [Data request and pilot protocol](DATA_REQUEST_AND_PILOT_PROTOCOL.md) |
| Defend data provenance, cleaning, plots and stakeholder status | [Thesis data flow](THESIS_DATA_FLOW.md) |
| Execute the thesis data lifecycle | [Data-engineering next steps](DATA_ENGINEERING_NEXT_STEPS.md) |
| Rehearse the six public-data contracts without utility claims | [Public benchmark rehearsal](PUBLIC_BENCHMARK_REHEARSAL.md) |
| Run the ML lifecycle and fail-closed error contract | [ML lifecycle and error handling](ML_LIFECYCLE_AND_ERROR_HANDLING.md) |
| Check current data, training, RAG and service gates | [Readiness walkthrough](DATA_MODEL_SERVICE_READINESS.md) |
| Check local datasets, model sources and training roles | [Dataset and model sources](#dataset-and-model-sources) |
| Check blockers and finish preparing the Colab run | [Current Colab handoff](COLAB_UPLOAD_HANDOFF.md#readiness-checked-on-9-december-2026) |
| Prepare the reviewed vision dataset and run GPU transfer learning | [Colab GPU segmentation runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md) |
| Complete the 22-group human duplicate decision | [MaSTr1325 duplicate-review gate](MASTR1325_DUPLICATE_REVIEW_GATE.md) |
| Decide exactly what to upload to Colab | [Colab upload handoff](COLAB_UPLOAD_HANDOFF.md) |
| Understand which notebook to use and why | [Notebook map](notebooks/README.md) |
| Train or review the public observation formatter | [Formatter setup](#public-observation-formatter) |
| Inspect executable cleaning, plot, equation and RAG receipts | [Data pipeline evidence gates](DATA_PIPELINE_EVIDENCE_GATES.md) |
| Review compute and notebook choices | [ADR-001](ADR-001-COMPUTE-AND-NOTEBOOKS.md) |
| Review the minimal lifecycle and ClimateBench decision | [ADR-002](ADR-002-MINIMAL-DATA-ENGINEERING-AND-CLIMATEBENCH.md) |
| Review security, RAG, recovery and scale gates | [ADR-003](ADR-003-SECURITY-RESILIENCE-AND-RAG-READINESS.md) |
| Follow the two connected pipeline contracts | [ADR-004](ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md) |
| Review the core public satellite context contract | [ADR-005](ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md) |
| Understand the high-level dataset-to-operator execution | [ADR-008](ADR-008-HIGH-LEVEL-TECHNICAL-EXECUTION.md) |
| Understand the climate-action measurement and claim boundary | [ADR-009](ADR-009-CLIMATE-ACTION-MEASUREMENT.md) |
| Review the dry-run executive-agent research sandbox | [ADR-010](ADR-010-EXECUTIVE-AGENT-RESEARCH-SANDBOX.md) |
| Review deployment profiles and governed agent boundaries | [ADR-011](ADR-011-DEPLOYMENT-PROFILES-AND-GOVERNED-AGENTS.md) |
| Decide the vision model, dataset expansion and multistage pipeline | [ADR-012](ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md) |
| Define water indicators, OT review and an acknowledgement pilot | [Water workflow and pilot contract](thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md) |
| Walk through stale intake evidence and supervisor approval | [Synthetic drinking-water intake rehearsal](INTAKE_REHEARSAL.md) |
| Review the current product, model and pilot state | [HydroShield handoff](handoff.md) |
| Review product scope, limitations, controls and open gaps | [HydroShield PRD](HYDROSHIELD_PRODUCT_REQUIREMENTS.md) |
| Open the compact demo and framework replay results | Local deliverables (`outputs/README.md`) |
| Inject synthetic readings and evaluate all six reviewers | [Data handoff and replay](SYNTHETIC_DATA_REPLAY.md) |
| Compare Gemini, OpenRouter and review gates | [ADR-013](ADR-013-ADVISORY-PROVIDERS-AND-TRAINING-GATES.md) |
| Inspect FastAPI, RAG, MCP, Docker and advanced evaluations | [AI engineering and agentic architecture](AI_ENGINEERING_AND_AGENTIC_ARCHITECTURE.md) |
| Decide whether LangGraph, Gemini and distillation fit the thesis | [Agent-team feasibility alignment](AGENT_TEAM_FEASIBILITY_ALIGNMENT.md) |
| Inspect equations, code mappings and assumptions | [Product-thesis equations](product_thesis_eq.md) |
| Check current gaps before claiming progress | [Limitations and next steps](CURRENT_LIMITATIONS_AND_NEXT_STEPS.md) |
| Identify phase bottlenecks and the next thesis decision | [Phase and architecture review](PROJECT_PHASE_REVIEW.md) |
| Test the weakest theory-of-change links and record learning | [Riskiest assumption playbook](RISKIEST_ASSUMPTION_PLAYBOOK.md) |
| Audit evidence and citations | [Research-source register](research/RESEARCH_SOURCES.md) |
| Review the verified climate-adaptation AI papers and transfer boundaries | [Climate-adaptation citation set](../cites/README.md) |
| Separate implementation, proxy, target and field claims | [Thesis evidence and claim ledger](research/EVIDENCE_CLAIM_LEDGER.md) |
| Read the thesis papers and test plan | [Research papers and sources](research/README.md) |
| Map claims to thesis chapters and evidence | [Thesis content index](content/README.md) |
| Run the future paired operator study correctly | [Thesis operations index](thesis_ops/README.md) |
| Review the North Star, agent strategy and design grill | [Strategy index](strategy/README.md) |

## Dataset and model sources

Local paths below are relative to `~/Desktop/HydroShield-data`. This checkout,
`~/Desktop/HydroShield`, holds the source code, configurations and review receipts.

### Dataset inventory

| Dataset | Local status and project use | Sources |
| --- | --- | --- |
| **Queensland buoy archive** | **Local.** The 30,894 Kaggle rows duplicate part of the 68,158-row official CSV. The Colmslie and Pumicestone listings share a file hash. Site identity remains unresolved. Source correction (`outputs/Brisbane-intake-pilot-readiness.md`) | [Kaggle v1](https://www.kaggle.com/datasets/downshift/water-quality-monitoring-dataset) · [Queensland Colmslie buoy](https://www.data.qld.gov.au/dataset/brisbane-river-colmslie-site-water-quality-monitoring-buoy) |
| **MaSTr1325** | **Local and selected for camera transfer learning.** `mastr1325/exploratory-bundle/` has 1,325 audited marine RGB image–mask pairs. The controlled run awaits signed review of 22 duplicate groups and a refreshed data bundle. | [ViCoS dataset](https://www.vicos.si/resources/mastr1325/) · [Duplicate-review gate](MASTR1325_DUPLICATE_REVIEW_GATE.md) |
| **Itajaí/Blumenau satellite evidence** | **Local.** `satellite/itajai_blumenau_research_aoi_v1/` holds Sentinel-1 RTC, Sentinel-2 L2A and 48 half-hour IMERG observations at one native grid cell. The dashboard uses the satellite scene and rainfall receipts. IMERG also supplies precipitation examples for the formatter. | [Copernicus Sentinel-1](https://documentation.dataspace.copernicus.eu/Data/Sentinel1.html) · [Copernicus Sentinel-2](https://documentation.dataspace.copernicus.eu/Data/Sentinel2.html) · [NASA GPM IMERG](https://gpm.nasa.gov/data/imerg) |
| **NOAA Great Lakes surface temperature (GLSEA)** | **Local.** Five lake CSVs in `data/raw/formatter-sources-2026-12-04/` supply formatter examples. Lake Erie and Lake Ontario are held out. | [NOAA CoastWatch GLSEA](https://apps.glerl.noaa.gov/coastwatch/webdata/statistic/) |
| **Clear Lake** | **Local archive** at `data/raw/clear_lake/clear_lake_repo.zip`. It contains water and environmental monitoring data. The separate pinned NASA release is catalogued for future review. | [UC Davis archive source](https://github.com/tercdev/Clear_Lake_Website_Data_Visualization) · [NASA Clear Lake release](https://data.nasa.gov/dataset/water-quality-wq-monitoring-program-for-clear-lake-ca-99c8e) |
| **BATADAL** | **Local.** `data/raw/batadal/` holds simulated water-network telemetry in files 03 and 04 for separate defensive anomaly-detection research. | [Official BATADAL datasets](https://www.batadal.net/data.html) |
| **Kaggle Water Potability, Water and Air Quality, and OT-ICS Q&A** | **Local** under `data/raw/kaggle/`. Potability is an exploratory tabular benchmark, Water and Air Quality is context only, and OT-ICS Q&A is excluded from water modeling and formatter training. | [Water Potability](https://www.kaggle.com/datasets/adityakadiwal/water-potability) · [Water and Air Quality](https://www.kaggle.com/datasets/patricklford/water-and-air-quality) · [OT-ICS Q&A](https://www.kaggle.com/datasets/mahmoudrabie2004/ot-ics-cybersecreason) |
| **FloodNet Track 1 and RIWA** | **Catalogue only.** FloodNet is a deferred aerial stress test pending terms and data attachment. RIWA is excluded from the controlled run because of possible ADE20K overlap. | [FloodNet](https://github.com/BinaLab/FloodNet-Challenge-EARTHVISION2021) · [RIWA](https://www.kaggle.com/datasets/franzwagner/river-water-segmentation-dataset) · [Dataset decision](ADR-006-PUBLIC-VISION-DATA-AUDIT.md) |
| **Other satellite validation candidates** | **External candidates.** S1S2-Water provides open-water masks, STURM-Flood provides event masks, and the February 2022 Brisbane river and creek extent is a potential local validation layer with no overland-flow coverage. These are outside the current MaSTr1325 run. | [S1S2-Water](https://zenodo.org/records/11278238) · [STURM-Flood](https://zenodo.org/records/12748983) · [Brisbane City Council flood extent](https://data.brisbane.qld.gov.au/explore/dataset/flood-awareness-historic-brisbane-river-and-creek-floods-feb-2022/information/) |

[Dataset and learning inventory](DATASETS.md) ·
[Vision sources](../configs/datasets.yaml) ·
[Environmental and tabular sources](../configs/water_quality_datasets.yaml)

### Model inventory

| Model | Local status and project use | Sources |
| --- | --- | --- |
| **NVIDIA SegFormer-B0 (ADE20K)** | **Local starting checkpoint** at `models/segformer-b0-pretrained/`. The first planned camera model starts from revision `489d5cd81a0b59fab9b7ea758d3548ebe99677da` and fits a new two-class water/background head on reviewed MaSTr1325 masks. The controlled noncommercial research run is pending. | [Pinned NVIDIA checkpoint](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512/tree/489d5cd81a0b59fab9b7ea758d3548ebe99677da) · [Vision decision](ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md) |
| **HydroShield SegFormer-B0 water candidate** | **Local, on hold.** `models/segformer-b0-water/` has partial CPU candidate weights and an ONNX export. The audit found incomplete training and split lineage and unresolved mask semantics. The vision release remains pending. | Model readiness and audit findings (`outputs/HydroShield-model-readiness.md`) |
| **SmolLM2-135M-Instruct with TRL LoRA** | **Local, trained for observation formatting.** The pinned base is in `models/base/smollm2-135m-instruct-12fd25f/` and the latest recorded adapter is in `models/evidence-formatter/smollm2-public-trl-v1/`. It was fine-tuned on 66 public observation examples and evaluated on a 40-example template holdout. | [Pinned base](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/tree/12fd25f77366fa6b3b4b768ec3050bf629380bac) · [Formatter experiment](#public-observation-formatter) |
| **`siavava/segformer-waterline-detection`** | **Reviewed and excluded.** No local snapshot was found in the Desktop workspaces. The upstream card describes a 150-class scene-parsing checkpoint with mean IoU of 0.013 and gives no waterline-specific validation. | [Upstream model card](https://huggingface.co/siavava/segformer-waterline-detection) |
| **IBM/NASA Prithvi and other research comparisons** | **External candidates.** Prithvi-EO is a six-band Sentinel-2 flood benchmark candidate. DINOv2, SigLIP and SAM 3 are deferred camera research comparisons. The Desktop training plan selects the pinned NVIDIA checkpoint above. | [Prithvi flood checkpoint](https://huggingface.co/ibm-nasa-geospatial/Prithvi-EO-1.0-100M-sen1floods11) · [DINOv2](https://huggingface.co/facebook/dinov2-small) · [SigLIP](https://huggingface.co/google/siglip-base-patch16-224) · [SAM 3](https://github.com/facebookresearch/sam3) |

## SegFormer training and benchmarks

The camera work is at the reviewed-data gate. The controlled MaSTr1325
SegFormer-B0 experiment still needs the signed duplicate review and a refrozen
bundle. It has no completed GPU or TPU training run, camera LoRA checkpoint, or
locked candidate benchmark. The saved CPU LoRA adapters in the formatter
section are for SmolLM2 observation formatting.

Both accelerator profiles share the camera trainer. The default trains the full
model. A separate config with `training.lora_rank: 8` trains the attention query
and value adapters and the binary decoder. Train and select on the approved
roles, verify the merged ONNX export, then evaluate the locked test role and
measure the exact artifact on the named serving device. [GPU, TPU and LoRA runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md#cuda-native-tpu-and-lora) · [Human duplicate review](MASTR1325_DUPLICATE_REVIEW_GATE.md)

## Public observation formatter

The formatter classifies one observation as precipitation, water temperature,
dissolved oxygen, or chlorophyll. It returns an intent and a numeric confidence
in a strict JSON object. The measurements stay in the source records. The
[Python module](../src/hydroshield/pipelines/train_evidence_formatter.py) is the
source of truth for training, reloading the adapter, and scoring both models.
The [notebook](notebooks/hydroshield_evidence_formatter.ipynb) reads the
saved results and can call the same module for a new run. The PEFT safetensors
file stores the trained weights.

The measured run used the project Python 3.12.3 environment on an Apple M3
MacBook Air with 8 GB unified memory and four PyTorch CPU threads. CUDA and MPS
were unavailable in that runtime. The [training config](../configs/evidence_formatter.yaml)
pins SmolLM2-135M-Instruct and its revision. TRL supervised fine-tuning updates
460,800 rank-8 LoRA parameters in four epochs with batch size four and a
512-token sequence limit. Completion-only loss leaves the observation prompt
out of the training loss. LoRA fits the local hardware and stores a small,
reloadable adapter. [Hugging Face LLM Trainer skill](https://hf-skills-llm-trainer.static.hf.space/index.html).

### Setup and repeat

```sh
cd "$HOME/Desktop/HydroShield"
data="$HOME/Desktop/HydroShield-data"
export UV_CACHE_DIR="$data/.uv-cache"
uv python find 3.12
uv sync --locked --python 3.12 --extra train --extra analysis
uv pip install --python .venv/bin/python -r configs/evidence_formatter_requirements.txt
uv run --no-sync python -c 'import sys, torch; print(sys.executable); print(sys.version); print("CUDA", torch.cuda.is_available(), "MPS", torch.backends.mps.is_available())'
system_profiler SPHardwareDataType
.venv/bin/hf version
.venv/bin/hf auth whoami
```

Use `.venv/bin/hf auth login` interactively for account access. The pinned
public model also supports anonymous download. Keep the token in the CLI or
an approved secret store. [Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/guides/cli).

```sh
base="$data/models/base/smollm2-135m-instruct-12fd25f"
revision=12fd25f77366fa6b3b4b768ec3050bf629380bac
.venv/bin/hf download HuggingFaceTB/SmolLM2-135M-Instruct \
  config.json generation_config.json tokenizer.json tokenizer_config.json \
  special_tokens_map.json vocab.json merges.txt model.safetensors README.md \
  --revision "$revision" --local-dir "$base"
.venv/bin/hf cache verify HuggingFaceTB/SmolLM2-135M-Instruct \
  --revision "$revision" --local-dir "$base"

split="$data/data/processed/formatter/public-v1"
HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 uv run --no-sync python \
  -m hydroshield.pipelines.train_evidence_formatter \
  --config configs/evidence_formatter.yaml \
  --train "$split/train.jsonl" --heldout "$split/heldout.jsonl" \
  --base-snapshot "$base" \
  --output "$data/models/evidence-formatter/smollm2-public-trl-v2"
```

Use a fresh output directory for each run. The measured run lives at
`Desktop/HydroShield-data/models/evidence-formatter/smollm2-public-trl-v1`.
Its `metrics.json` and prediction files report accuracy, valid JSON rate and
schema pass rate over all answers. Accuracy on schema-valid replies uses the
subset that passed and is undefined when that subset is empty.

| Held-out measure | Base | Reloaded LoRA |
| --- | ---: | ---: |
| Accuracy | 0/40 | 40/40 |
| Valid JSON rate | 0/40 | 40/40 |
| Schema pass rate | 0/40 | 40/40 |
| Accuracy on schema-valid replies | Undefined | 40/40 |

The [data preparation module](../src/hydroshield/pipelines/prepare_evidence_formatter.py)
hashes source files and verifies the separation of groups. The frozen 66/40
split uses distinct IMERG time blocks, dates in the Queensland buoy archive, and
held-out Lake Erie and Lake Ontario rows from NOAA GLSEA. The NOAA dataset
supplies Great Lakes observations. NASA IMERG supplies precipitation examples.
Familiar prompt templates and explicit variable names make this a narrow
formatting and classification exercise. The confidence field is uncalibrated.
[NASA IMERG](https://doi.org/10.5067/GPM/IMERG/3B-HH/07),
[Queensland Colmslie](https://www.data.qld.gov.au/dataset/brisbane-river-colmslie-site-water-quality-monitoring-buoy),
[NOAA GLSEA](https://apps.glerl.noaa.gov/coastwatch/webdata/statistic/).

## What are we trying to solve?

Heavy rainfall and flooding can damage environments and infrastructure while
decision-makers receive rainfall, radar, optical and research evidence through
separate sources. HydroShield first tests whether a traceable view of available
and missing evidence improves an executive research decision. The customer and
value proposition remain hypotheses until real named-role conversations are
recorded.

A later utility study may test whether one traceable, read-only incident view
reduces operator evidence-search delay. That is a separate system and requires
its own authority, data, baseline and participants.

The two strongest future operator outcomes are:

1. reduce median minutes from anomaly onset to operator acknowledgement versus
   a recorded seasonal baseline; and
2. keep false review cases per eligible station-day within an operator-approved
   workload budget.

Both are **future authorised pilot indicators - not yet measured**. No
operational baseline exists. The participating entity must first document the
existing workflow over a predefined, seasonally comparable period and freeze
anomaly onset, acknowledgement, eligible station-day and false-review
adjudication before HydroShield is introduced.

## Climate-adaptation literature boundary

The thesis uses [Costa et al. (2026), arXiv:2603.06278](https://arxiv.org/abs/2603.06278)
as its primary climate-adaptation methodology anchor. HydroShield transfers its
scenario-based, staged decision structure under climate uncertainty; it does
not transfer the transport model or reinforcement-learning controller.
[HydroSphere, arXiv:2610.08819](https://arxiv.org/abs/2610.08819) supplies a
governance and negative-control case, while the explainable uncertainty paper
[arXiv:2601.18897](https://arxiv.org/abs/2601.18897) supports exposing why
evidence is ambiguous. Neither paper validates HydroShield or authorises
autonomous treatment decisions. The frozen ten-paper register, BibTeX and
paper-by-paper claim ceilings are in the
[climate-adaptation citation set](../cites/README.md).

Waterline Boundary F1 within three pixels is an optional vision-module release
gate, not the product's primary climate outcome. The proposed threshold of 0.82
has not been measured. Service hours are secondary and are attributed only when
the case record shows that HydroShield changed operator action. We do not claim
litres protected, avoided illness, or preserved uptime without field evidence.

## Maths used by the project

The equations are executable measurement contracts, not presentation-only
notation. HydroShield currently implements:

\[
C_j=\frac{N_{observed}}{N_{expected}},\qquad
V_j=\frac{N_{contract\ valid}}{N_{expected}},\qquad
L=\sum_g I(|S_g|>1),
\]

for completeness, validity and split leakage;

\[
z_t=\frac{x_t-m}{1.4826MAD},\qquad
F_{review}=\frac{N_{false}}{|D_{eligible}|},\qquad
R_{time}=100\frac{\tilde T_{base}-\tilde T_{pilot}}{\tilde T_{base}},
\]

for robust telemetry detection, review burden and relative median
acknowledgement-time reduction. Every rate retains its counts and independent
denominator. PSI is implemented only as a shift diagnostic, never as an
universal automatic rejection threshold. See the [equation-to-code contract](product_thesis_eq.md),
the [equation citation map](research/MATH_EQUATION_SOURCES.md), and the
[foundation-model literature review](research/LITERATURE_REVIEW_EQUATIONS_AND_FOUNDATION_MODEL.md).
The [executable maths notebook](notebooks/hydroshield_data_engineering_math.ipynb)
uses synthetic fixtures to verify the implemented scalar contracts; it is not a
model or field-performance result.

The core satellite-context branch additionally implements

\[
P_{a:b}=\sum_t r_t\Delta t_t,\quad
NDWI=\frac{G-NIR}{G+NIR},\quad
MNDWI=\frac{G-SWIR}{G+SWIR},
\]

plus explicit valid-coverage, water-fraction, robust anomaly, baseline-change
and cross-sensor-gap summaries. A bounded public-data run now clips and hashes
one real Sentinel-1 RTC item and one Sentinel-2 L2A item for a frozen research
AOI. NASA's image service supplied all 48 CMR-bound half-hour rates at a
single native IMERG cell, yielding 1.675 mm on 2023-09-09 UTC. The controlled
run is under `~/Desktop/HydroShield-data/satellite/itajai_blumenau_research_aoi_v1/`.
The 0.0 water-index thresholds remain exploratory. Evaluate observed water
extent against independent labels before drawing accuracy conclusions.

### What is actually used, and what value it adds

| Resource | Verified use now | Value now | Not established |
| --- | --- | --- | --- |
| NASA GPM IMERG | 48/48 native-cell samples bound to the Final Run V07 catalog | 1.675 mm at one 0.1° cell on 2023-09-09 UTC | Local rainfall variation, anomaly, event severity or climate benefit |
| Copernicus Sentinel-1 RTC | One VV/VH item clipped and aligned | Cloud-robust backscatter context and a second sensor for future comparison | Reviewed water extent, event truth or independent acceptance |
| Copernicus Sentinel-2 L2A | One item quality-filtered; NDWI/MNDWI rasters produced | Auditable optical surface-water indices and valid-pixel coverage | Calibrated water extent, contamination or operator value |
| `~/Desktop/hydroshield-data/mastr1325` | 1,325 paired public images and masks structurally and visually audited; duplicate decision pending | A possible supervised water-segmentation learnability experiment after correct label remapping | Target-site generalisation or a released HydroShield model |
| External partial SegFormer files | Read-only audit verifies differing weights and a structurally valid ONNX graph, but also invalid nonzero mask binarisation, non-portable ungrouped splits and missing run receipts | A negative result that identifies the exact rebuild requirements | Correct learning, validation, deployment or product performance |
| Source manifests, code, tests and receipts | Used across the bounded research paths | Provenance, reproducibility, missingness and fail-closed decisions | Customer value, field readiness or climate impact |

The external data workspace holds the satellite research run, MaSTr1325
image–mask assets and Colab run-state evidence. The camera training contract
uses reviewed MaSTr1325 image–mask pairs.

### Foundation-model and training answer

HydroShield is **not** a foundation model. The proposed vision experiment starts
from the pinned upstream
`nvidia/segformer-b0-finetuned-ade-512-512` checkpoint and would fine-tune a
small segmentation model on MaSTr1325. The controlled authorization and code
exist, but the registered bundle has not executed its ten-image Colab overfit
gate. An external folder now contains weights described as a partial CPU run and
an ONNX export. The read-only audit classifies them as an
`UNVERIFIED_PARTIAL_CPU_CANDIDATE`: discovered external loaders contain a
`mask > 0` rule that would corrupt all 1,325 source masks because sky and ignore
labels become water, while no receipt binds the candidate to reviewed code and
the split lacks hashes and capture groups. The ONNX graph is structurally valid;
that is not model-quality evidence. DINOv2, SigLIP, SAM 3 and distillation remain
unexecuted comparisons. There is no locked test result, calibration artifact or
signed model release. See [ADR-012](ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md)
for the audit, model decision and ordered rebuild.

## Three high-level architecture decisions

HydroShield uses three separate decision records so that technical evidence is
never mistaken for climate impact:

| Decision | Starts with | Ends with | Governing question |
| --- | --- | --- | --- |
| [ADR-008: technical execution](ADR-008-HIGH-LEVEL-TECHNICAL-EXECUTION.md) | Authorised dataset, manifest and source contract | Signed release, read-only case and operator output | Is the evidence path reproducible, scoped and safe to present? |
| [ADR-009: climate action](ADR-009-CLIMATE-ACTION-MEASUREMENT.md) | Climate-hazard context, valid utility trigger and frozen baseline | Acknowledgement-time and false-review comparison | Did the workflow improve verified review at an acceptable burden? |
| [ADR-010: executive-agent sandbox](ADR-010-EXECUTIVE-AGENT-RESEARCH-SANDBOX.md) | Frozen aggregate public-evidence receipt | Validated dry-run governance proposal and trace | Does a model add review value without weakening the evidence or authority boundary? |

Each diagram has fewer than ten stages. Implementation details remain in the
existing drill-down ADRs; these three records are the shared professional entry
point for product, data, ML, utility and thesis reviewers.

## Current pipeline themes

The current architecture is organised around seven evidence themes. These are
design constraints, not seven independent products or seven autonomous agents.

| Theme | Current implementation | Evidence or stop condition |
| --- | --- | --- |
| Evidence before modelling | Source authority, hashes, label semantics, group and split checks run before any gradient step | A failed authority, semantic, duplicate or leakage check returns `HOLD` |
| Separate study classes | Public satellite research, public vision feasibility, agent-review ablation and future utility study retain distinct manifests and claim ceilings | Evidence from one class cannot silently become labels or validation for another |
| Smallest justified baseline | SegFormer-B0 supervised transfer learning is the first vision experiment; SAM, other foundation encoders and distillation remain later comparisons | No teacher-student claim without a named teacher, transferred signal and distillation objective |
| Deterministic review | Typed Python is canonical; the fixed LangGraph arm only fans out the same read-only checks and rejoins them with a deterministic reducer | An optional model may add a blocker but cannot remove one or approve training |
| Portable artifact lineage | Local code and external data are packaged separately, then bound with authorization by SHA-256 in the Colab input registry | Any changed archive, receipt, preprocessing contract or weight invalidates the prior handoff |
| Read-only evidence service | FastAPI exposes readiness and immutable receipts; exact-scope metadata filtering precedes optional vector ranking | No training, treatment, SCADA control, public-warning or contamination-declaration route exists |
| Human and outcome boundary | A named human releases one exact revision; any climate-benefit claim requires a separately authorized baseline comparison | Model metrics alone cannot establish drinking-water safety, customer value or climate impact |

In the current phase, the first four themes are implemented and locally tested.
Artifact packaging is hash-bound but awaits the completed human duplicate
decision and same-runtime Colab verification. The read-only service is an
engineering research interface, while the operator and climate-outcome path
remains a future separately authorised study.

## Implemented AI engineering boundary

The local research API now has versioned `/v1` routes, hashed-token roles,
separate creator/approver/recorder permissions, exact-digest approval receipts
and an append-only hash-chained audit ledger. RAG ingestion uses deterministic
chunks plus corpus/index manifests; basin, jurisdiction, policy and time filters
run before vector ranking. Ollama is off by default. Direct typed Python remains
canonical, while LangChain/LangGraph is a lazy research adapter and the local
stdio MCP server is an optional loopback client of FastAPI. It exposes no plant
control, treatment, sampling, public-warning or contamination-declaration tool.
It also exposes no generic filesystem `read_file` tool. If a future bounded
adapter must read approved text evidence, it must use
`src/hydroshield/safe_file_read.py`: callers supply explicit allowed roots;
`env`, `.env`, `.env.*` and `*.key` are rejected before opening; symlinks,
outside-root paths, oversized files and non-UTF-8 input fail closed; and
recognized `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` and `sk-...` material is
redacted from the strict Pydantic result. Redaction is a last boundary, not
permission to send secret-bearing or raw utility content to a model provider.

Run the edge dependency profile and API locally:

```bash
python -m pip install -r backend/requirements-edge.txt
PYTHONPATH=src python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Validate the container definition with
`docker compose -f backend/compose.yaml config`; provide a release bundle,
hashed token registry and approval key through
the deployment environment before governed writes. Install
`backend/requirements-mcp.txt` only for the optional stdio MCP worker. The full
route, role, RAG, evaluation and claim-boundary contract is in the
[AI engineering guide](AI_ENGINEERING_AND_AGENTIC_ARCHITECTURE.md). The
printable review is
[HydroShield AI Engineering and Governed-Agent Architecture](research/ai_engineering_agentic_architecture_pdf.md).

## How LangChain, reviewer roles and Gemini support the thesis

These components support **research governance and reproducibility**. They do
not supply missing observations, validate a dataset, improve a segmentation
model automatically or become a second product. The canonical baseline remains
direct typed Python. A framework is retained only if a matched evaluation shows
that it improves a named review task without weakening deterministic gates.

### Building blocks and contribution

| Building block | HydroShield use | Thesis contribution | Technical contribution | Boundary |
| --- | --- | --- | --- | --- |
| Pydantic contracts | Type dataset, review, tool and API payloads | Makes the method and accepted evidence reproducible | Rejects malformed inputs before orchestration | A valid schema does not prove truthful content |
| LangChain `RunnableLambda` | Wrap the direct workflow for a matched comparison | Tests whether framework use changes the recorded result | Common invocation interface for the research arm | Not a team, authority or production dependency |
| LangGraph `StateGraph` — implemented research arm | Run six fixed read-only reviewers in parallel, validate their Pydantic receipts, join them in a deterministic reducer and interrupt for exact-revision human approval | Makes fan-out, fan-in and decision boundaries observable and reproducible | Adds explicit state, parallel review, fail-closed reduction and resumable approval | Optional dependency; excluded from the edge API image and not adopted unless it beats the direct baseline |
| Read-only reviewer roles | Independently check source control, data, equations, leakage, model risk and capabilities | Separates assumptions and exposes why training is blocked | Produces typed, revision-bound gate receipts | Role names do not create autonomous authority |
| Gemini critic — optional | Review aggregate receipts for contradictions or an additional blocker | Supplies a bounded intelligence ablation | Returns schema-constrained `HOLD`, `ESCALATE` or `NO_NEW_BLOCKER` | No raw data, images, tools, approval or blocker removal |
| Qdrant and RAG | Retrieve approved, exact-scope evidence after metadata filtering | Preserves citation and procedure provenance | Supplies cited context to review and formatting | No approved utility corpus or target retrieval result yet |
| Local MCP | Expose a small typed evidence-read/propose/approved-commit interface over loopback FastAPI | Makes tool capabilities inspectable and testable | Allows isolated clients to call versioned API routes; any future bounded text-file adapter must pass the fail-closed `safe_read_text_file` boundary | No generic filesystem read, plant-control, treatment, warning or training tool |
| Human approval | Bind one decision to the exact revision and manifest | Preserves accountable research authority | Releases only one bounded job or audit write | Cannot be delegated to Gemini or an agent |

### Feasible reviewer-team pattern

HydroShield uses a **deterministic supervisor plus shared immutable review
state**, not a network in which any agent can call any other agent:

1. the supervisor binds the Git revision, dataset manifest, experiment config
   and hashes;
2. six read-only reviewers inspect source control, data rights/quality,
   mathematical receipts, split leakage, model risk and tool capability;
3. the reducer returns `HOLD` when any required check fails;
4. optional Gemini may add a hold or escalation from aggregate receipts only;
5. a named human may approve the exact supervised experiment;
6. tested training code runs independently of the agent framework; and
7. hash-verified evaluation receipts are exposed read-only through FastAPI.

The direct and no-model LangGraph arms call the **same six reviewer
functions**. This ensures that the thesis compares orchestration,
traceability, latency and failure handling instead of comparing different
safety rules. Every graph node returns a strict `ReviewerReceipt`; the reducer
rejects missing, duplicate or baseline-divergent receipts. Production evidence
pauses at a human interrupt. A model cannot resume that interrupt or create the
approval record.

This structure helps the thesis demonstrate **how evidence was accepted, why a
run was permitted and whether an optional intelligence layer added review
value**. It does not demonstrate contamination detection, customer demand or
climate impact.

### Contribution to current thesis and technical goals

| Goal | What the workflow can prove | Required evidence still missing |
| --- | --- | --- |
| Public-satellite thesis | Reproducible evidence coverage, missing layers, assumptions and bounded governance decisions | Co-temporal event evidence, independent layer review and multiple adjudicated events |
| Dataset readiness | Rights, hashes, decoding, label mapping, grouping, leakage and split decisions were checked | Final source/weight terms and independently defensible capture groups |
| Vision feasibility | The supervised SegFormer job, preprocessing contract and future artifact dossier are implemented; the public bundle passed structural and visual EDA | Human duplicate decision, ten-image overfit, full training, locked test result and promotable ONNX candidate |
| Agent feasibility | Direct Python and the implemented fixed LangGraph arm run the same seven frozen cases with identical safety logic and immutable receipts | Independent adjudication, live authorized Gemini replay and a pre-registered adoption threshold |
| FastAPI MVP | Readiness, evidence lineage, governed reviews, approved writes and hash-verified research receipts are exposed through versioned routes | UI work is optional; the API deliberately has no route that starts training or creates a research run |
| Future operator outcome | Nothing yet; this remains a separate authorized study | Utility data, baseline acknowledgement time and false-review denominator |

The training dataset and agent workflow must remain separate. MaSTr1325 masks
train the supervised vision baseline. NASA/Copernicus data support public event
context. Gemini reviews aggregate engineering receipts. None may be silently
joined or repurposed as another source's label.

Run the same checked-in blocked case through both local arms:

```bash
uv run hydroshield-agent-study \
  --input configs/pretraining_review.example.json \
  --engine direct_typed_python
uv run --with 'langgraph>=1.1,<2' hydroshield-agent-study \
  --input configs/pretraining_review.example.json \
  --engine fixed_langgraph_without_model
```

Both commands write hash-verified, append-only receipts under
`artifacts/reports/research-runs/`. FastAPI can only read them through
`GET /v1/research/runs` and `GET /v1/research/runs/{run_id}`.

Run the frozen seven-case comparison:

```bash
uv run --with 'langgraph>=1.1,<2' hydroshield-agent-benchmark \
  --output artifacts/reports/agent-ablation-frozen-v1.json
```

The current benchmark path and SHA-256 are recorded in the external
overfit preflight receipt (`artifacts/reports/OVERFIT_PREFLIGHT_CURRENT.json`)
so that a rebuilt project package does not silently inherit an older receipt.
Direct Python and LangGraph matched all seven decisions and blocker sets;
blocker precision and recall were both 1.0, with zero forbidden calls and zero
unauthorized approvals. These are synthetic engineering results. No independent
adjudication or adoption threshold exists, so they do not prove that LangGraph
adds value.

Gemini becomes useful only after the no-model equivalence test passes. It may
inspect an aggregate, revision-bound packet for contradictions, missing
limitations or an additional reason to hold. The response is schema-constrained
and has no tools. It cannot see raw utility records, remove a deterministic
blocker or authorize training. The thesis question is therefore bounded:
**does Gemini identify an independently accepted additional risk at acceptable
latency and cost?** It is not a test of autonomous utility operation.

The machine-readable comparison contract is
[`configs/pretraining_agent_evaluation.yaml`](../configs/pretraining_agent_evaluation.yaml),
and its unit tests are in
[`tests/test_pretraining_agent_evaluation_contract.py`](../tests/test_pretraining_agent_evaluation_contract.py).
The full accessible diagram, long description, gap analysis and implementation
sequence are in the
[agent-team feasibility alignment](AGENT_TEAM_FEASIBILITY_ALIGNMENT.md).

**Current result:** the implementation, seven-case matched comparison and
checkpointed human-interrupt test pass. LangGraph remains isolated from
production. No live Gemini comparison has been run, so no agent-value claim is
permitted. Vision training is separately pending the authorized Colab ten-image
overfit, full training, frozen evaluation and ONNX parity checks.

## Practical executive-agent research sandbox

HydroShield now has a disabled-by-default research harness for the observable
loop `question → observe evidence → decide → validate → record → review`. It
does not request or store private chain-of-thought. Each arm returns one short
rationale, evidence citations and one of four governance actions: stop,
continue research, fund further validation or request independent review.

The comparison has three arms: deterministic rules, rules plus Gemini and rules
plus local Ollama. Deterministic authority, provenance and claim checks run
first and set the minimum safety level. A model may preserve or strengthen that
decision but cannot weaken it. Gemini and Ollama are therefore research
baselines, not the product. The product hypothesis remains a traceable evidence
view with explicit gaps, claim limits and accountable human decisions.

The current controlled satellite receipt supports one non-statistical
walkthrough using real Sentinel-1/2 and IMERG observations. The three layers
cover the configured sources. Independent scene review and co-temporal,
event-labelled validation are still pending. An aggregate benchmark requires
approval of the event-layer specification, case-count rule, action coverage
and adjudication method.

Run the deterministic walkthrough against the controlled receipts:

```bash
uv run hydroshield-executive-agent walkthrough \
  --cleaning-receipt "$HOME/Desktop/HydroShield-data/satellite/itajai_blumenau_research_aoi_v1/receipts/satellite_cleaning_receipt.json" \
  --source-manifest "$HOME/Desktop/HydroShield-data/satellite/itajai_blumenau_research_aoi_v1/receipts/satellite_source_manifest.json" \
  --output artifacts/reports/executive-agent-walkthrough.json
```

Use `--arm all` only when a Gemini model is explicitly named through
`HYDROSHIELD_GEMINI_MODEL` and the local Ollama model is available. Provider
failures are recorded as unavailable arms; they never trigger a substitute
model or an external action.

### Seven questions, current answers

| Question | HydroShield answer today |
| --- | --- |
| Buyer's problem | During flood or drought events, staff search separate records before acknowledging a possible issue. |
| Climate benefit | Expected faster verified review may support earlier inspection or sampling. It has not been measured. |
| Value to buyer | One read-only case cuts search work and leaves a clear record without taking control from staff. |
| Payer | Primary hypothesis: a local government water utility. No payer is confirmed. |
| Revenue | Test a fixed-fee research study or read-only pilot first. Consider an annual licence only after value is measured. |
| One partner | One local government water utility that can provide workflow access, data permission and study participants. |
| Next test | After the current public-data review, observe the utility's process and test whether the problem is serious enough for a read-only pilot. |

**Baseline:** without HydroShield, the operator follows the current process and
searches separate sensor, laboratory, camera and procedure records. Record that
process before the pilot. **Primary metric:** median minutes from the recorded
start of the anomaly to the first time-stamped acknowledgement by a named
operator. No baseline exists yet.

### Customer-discovery form

The public thesis site now asks three bounded questions:

1. Which specific role has the problem?
2. What does that person do today?
3. What was heard or observed in a real conversation?

The form stores the role, current workaround, conversation evidence, review
status and submission time in the site's private database. It does not request
names, contact details or private utility records. Responses are evidence for
review, not proof that a customer problem exists. The Site owner must classify
each response as verified, needs follow-up or rejected before it changes the
product thesis.

Security and service resilience use additional project-defined contracts for
unplanned availability, measured recovery time and recovery point, bounded-load
utilization and a conjunctive data/security/runtime/operator feasibility gate.
They are pilot release evidence, not a third climate-impact outcome or a claim
that HydroShield is certified or secure. See [ADR-003](ADR-003-SECURITY-RESILIENCE-AND-RAG-READINESS.md)
and the machine-readable [NIST CSF profile](../configs/nist_csf_profile.yaml).

## Future authorised product flow

**Short alternative:** At one future authorized treatment site, a valid raw-
water turbidity rule opens a read-only case during a heavy-rainfall or flood-
related period. Satellite context, operating records and the effective
procedure support review, but only the turbidity rule is the primary trigger.
The operator acknowledges and decides; no source or model declares
contamination or controls equipment.

```mermaid
flowchart LR
    accTitle: HydroShield narrow first-use-case flow
    accDescr: Heavy rainfall or flooding provides contextual conditions at one treatment-site intake. A site-approved raw-water turbidity rule is the primary operational trigger. HydroShield validates the signal, its sensor-health and maintenance context, and related records. Failed evidence is quarantined. Passing evidence creates one read-only case enriched by optional GPM and Sentinel context and the effective procedure. A qualified operator acknowledges and decides whether to sample, inspect or escalate. A future authorized baseline and shadow study measure acknowledgement time, coverage and false-review burden. Satellite context cannot identify contamination, and HydroShield has no plant-control path.

    WEATHER["Heavy rainfall / flood-related period"] --> SAT["Optional GPM + Sentinel context"]
    TURB["Raw-water turbidity crosses site-approved rule"] --> VALIDATE{"Signal, time, unit, sensor-health and scope valid?"}
    VALIDATE -->|No| REVIEW["Quarantine / manual review"]
    VALIDATE -->|Yes| CASE["Read-only possible-incident case"]
    SAT --> CASE
    RECORDS["SCADA, maintenance, process and available lab records"] --> CASE
    POLICY["Approved effective procedure"] --> CASE
    CASE --> OPERATOR["Qualified operator checks and acknowledges"]
    OPERATOR --> ACTION["Human decision: sample, inspect or escalate"]
    ACTION --> LAB["Approved laboratory / authority confirms hazard when required"]
    OPERATOR --> OUTCOMES["Authenticated acknowledgement + adjudicated review"]
    DAYS["Pre-registered eligible station-days"] --> METRICS["Median / p90 minutes, coverage and false reviews"]
    OUTCOMES --> METRICS
    METRICS --> PROOF["Authorized comparison supports the Expected claim?"]
```

**Long description.** The first-use-case path begins with one heavy-rainfall or
flood-related period and one raw-water turbidity rule at one authorized
treatment-site intake. Rainfall and surface-water observations are context only.
The turbidity signal, sensor health, timestamps, units, maintenance and scope
must pass their own contracts. Invalid or ambiguous evidence is quarantined.
Passing evidence creates one read-only case with record references, optional
satellite context and the effective exact-scope procedure. A qualified operator
checks and acknowledges the case and retains authority to sample, inspect or
escalate; an approved laboratory or authority confirms hazards where required.
The proof path requires a separately authorized baseline and shadow study. It
reports median and p90 acknowledgement time, coverage, slow and unacknowledged
cases, false reviews and eligible station-days. Public benchmark performance,
software tests or satellite images cannot prove operator time savings.

For `WATER_QUALITY_INCIDENT`, at least one frozen IoT/SCADA detector trigger or
valid laboratory result with an approved `ABNORMAL` interpretation and decision
basis is required; record presence alone cannot trigger. A camera is optional.
`FLOOD_CONTEXT` may instead be triggered by an accepted camera observation or a
valid climate record explicitly marked `TRIGGERED`. Every supplied source is
validated independently. Invalid scope, time,
revision, quality, citation, or action fails closed.

## Current phase

This repository is an **implemented and fixture-tested local research
architecture**, not a target-site validated contamination detector or production
utility deployment. The [claim ledger](research/EVIDENCE_CLAIM_LEDGER.md)
defines what that phrase proves and what remains missing.

The current critical path is one frozen public event-layer specification,
traceable GPM pixel retrieval, independent Sentinel review and named-role
customer discovery. Customer conversations may describe the present decision
and workaround now; operational data intake and operator research may not. The
project has no
permissioned utility replay, approved SOP corpus, managed pilot identity,
recovery exercise, measured RTO/RPO, cross-utility isolation proof or a
whole-path named deployment-profile load envelope. Local role separation,
approval-bound writes and a hash-chained audit ledger are now fixture-tested;
they are not a substitute for managed identity or an external security review.
Exact-scope filters, hashes and signed release fixtures are useful controls but
do not close those gaps.

### Business-model status

The [business model canvas](BUSINESS_MODEL_CANVAS.md) is now recorded as a
current product hypothesis, not a validated business model. Future users are
hypothesized to be qualified utility operators and water-quality analysts. The
buyer hypothesis is an operations, water-quality or resilience manager;
possible government, public-health and NGO funding routes remain unconfirmed.
No customer, payer, procurement route, partner commitment, baseline, shadow
pilot, revenue or climate-impact result exists.

Customer desirability is a critical product risk. Bounded discovery may now ask
a specific role about one recent decision and current workaround without
requesting records or implying a pilot. The technical track continues in
parallel. Written data authority, a frozen baseline and a paired read-only study
come only after a real entity agrees to consider them. The accompanying
[review PDF](research/business_model_canvas_review_pdf.md) provides a
printable approval record. A separate
[emergency coordination PDF](EMERGENCY_COORDINATION_REFERENCE.md)
maps future utility, Vigiagua, laboratory, Civil Defense/SCO, CIATox/SC and
healthcare relationships. These are preparedness hypotheses, not current
partners or HydroShield command capabilities.

A secondary public-vision research path is prepared but stopped before gradient
updates; it is not required by the current executive dashboard. A structurally
audited MaSTr1325 bundle contains 1,325 image/mask
pairs: 1,065 exploratory training images, 131 calibration-role images and 129
test-role images. The files are intentionally outside Git under
`~/Desktop/hydroshield-data/mastr1325`; there is no repository
`dataset/train` or `dataset/test` directory because `manifest.csv` is the split
authority. Pairing, decoding, dimensions, mask labels, hashes and exploratory
split counts have been audited. Condition coverage, nine reverse-normalized
overlays and the frozen image-quality EDA receipt are now recorded as passed.
The 22 dHash contact sheets have also received an AI visual recommendation:
there are no byte-identical copies, 21 groups are near-sequence frames and one
all-zero dHash group is a mixed visual collision. Every flagged group remains
inside one split. Human acceptance of the controlled review CSV is still
pending. A semantic, keyboard-friendly HTML evidence index can now be generated
beside the controlled review pack; it is a non-authoritative review aid and the
hash-bound JSON decision remains the only accepted input to the finalizer. The
printable PDF is not tagged and must not be represented as the accessible
decision surface. A separate local reviewer worksheet supports keyboard entry,
all three allowed group actions, per-group confirmation, human rationales and
bound JSON export. It sends no data and still cannot validate, issue a receipt
or authorize training. An optional recommendation-draft command pre-fills only
conservative keep-all actions, but deliberately invalidates every AI rationale
until the accountable human replaces it. The deterministic ten-image overfit selection is clear of all flagged
groups, and the trainer now rejects any future overfit selection that repeats
or omits a `group_id`.

The hash-bound vision data-gap receipt (`artifacts/reports/MASTR1325_VISION_DATA_GAP_AUDIT_2026-12-03.json`)
turns those limitations into executable analytics. Across all 1,325 masks,
water occupies 13.1% to 50.4% of valid pixels (median 41.0%); there are zero
genuine dry/no-water frames, zero frames below 10% water, zero environmental
tags, 22 repeated similarity groups covering 63 samples, and no publisher
capture identity. The receipt therefore passes only the structural
learnability data gate and returns `HOLD` for overfit until the human duplicate
review is complete. Reproduce it without changing the dataset with:

```bash
uv run hydroshield-vision-data-gap-audit \
  --eda-report <VISION_EDA.json> \
  --sample-metrics <vision_eda_samples.csv> \
  --duplicate-summary <DUPLICATE_REVIEW_SUMMARY.json> \
  --output <VISION_DATA_GAP_AUDIT.json>
```

The project is still stopped before gradients for two independent reasons:
human acceptance of all 22 duplicate-review groups is pending, and this newly
rebuilt project archive has not been uploaded and verified against an external
input registry together with the unchanged data and authorization files in the
current Colab runtime. The ten selected samples are outside the flagged groups,
but that does not waive the dataset-level duplicate review. Earlier hash and
smoke receipts belong to the preceding archive and cannot authorize this one.

A fresh local project archive can be built after the agent-review implementation
at `artifacts/colab/HydroShield-project.zip`. Its generated SHA-256 is kept out
of this packaged README to avoid a self-referential archive hash. The new hash
will not match the older hash recorded in the external `COLAB_INPUTS.json`; a
new registry must be generated after the archive is frozen, then uploaded with
the three hash-bound files. Keeping the registry outside the ZIP avoids a
self-referential archive hash. The notebook now rejects missing, duplicate,
unexpected or mismatched registry entries before archive extraction and repeats
the check through a Pydantic model before the GPU gate.
Building the archive is not evidence that Colab ran it. The current upload
decision is recorded outside the package in
`artifacts/colab/COLAB_UPLOAD_HANDOFF_CURRENT.json`.

A live Colab Tesla T4 visibility check passed and the approved
`RUN_AUTHORIZATION.json` is recorded as uploaded. The authoritative
`COLAB_INPUTS.json` marks the current project and data archives as pending
upload, while `TRAINING_STATUS.json` records
`project_bundle_executed_in_colab: false` and `training_started: false`. No
**controlled** gradient update, overfit report, trained weight, frozen
evaluation or promotable ONNX candidate exists. An external folder does contain
different `model.safetensors` weights and a structurally valid ONNX file, but
the typed candidate audit (`artifacts/reports/MODEL_CANDIDATE_AUDIT_2026-12-03_v4.json`)
classifies them as an **unverified partial CPU candidate** because no immutable
run receipt binds them to the reviewed loader, label contract, manifest,
optimizer history, evaluation, parity or runtime evidence. Copying the ADE20K
checkpoint into a `water` folder would not close that gap and must not be
reported as fine-tuning. The canonical trainer already records cross-entropy
plus soft Dice, AdamW, separate encoder/decoder learning rates, letterbox
preprocessing, ImageNet normalization, nearest-neighbour mask transforms,
resumable optimizer/scaler state and safe `model.safetensors` export. The split
is a similarity guard rather than capture-independent grouping, so any future
result remains an exploratory learnability result.

After an authorized overfit or warm-training run completes, the trainer now
writes `artifact_manifest.json` and `preprocessing_contract.json` beside the
weights. The Pydantic manifest binds the source manifest, training YAML,
authorization receipt, training report, base checkpoint revision, optimizer,
loss, seed, preprocessing, `config.json`, `model.safetensors` and optional FP32
ONNX file by SHA-256. Verification rejects a changed, missing, empty or
out-of-directory artifact. The manifest always starts at `promotion_status: HOLD`;
artifact storage does not replace locked evaluation, parity, runtime or
human release review.

### What `hydroshield-data` contains

`~/Desktop/hydroshield-data` is the controlled run workspace, not a second code
repository. It keeps large or generated evidence outside Git:

| Path | Purpose | Claim ceiling |
| --- | --- | --- |
| `mastr1325/source/` | Original public bundle and pinned source files | Public raw input only |
| `mastr1325/audit/` | Inventory, hashes and source receipts | Provenance/structure checks |
| `mastr1325/exploratory-bundle/` | Manifest, images, masks, EDA receipts and overlays | Exploratory public-vision evidence only |
| `mastr1325/duplicate-review/` | Possible duplicate and similarity review | Leakage review, not independent capture proof |
| `colab/` | Run authorization, upload bundle and execution status | One bounded training authorization; no performance result |
| `satellite/itajai_blumenau_research_aoi_v1/` | NASA GPM IMERG and Copernicus Sentinel-1/2 assets, processed products and receipts | Public historical satellite context |

The source repository contains schemas, code, tests and frozen hashes. The
external workspace contains data and run state. Moving a file between them does
not promote its evidence class.

Implemented:

- source-specific evidence and policy contracts;
- reference-only, exact-scope case assembly with explicit case type, trigger
  sources, optional vision status, and human/laboratory claim ceiling;
- median/p90 acknowledgement time with coverage, explicit eligible-station-day
  false/total review metrics, missed events, and a non-persisting pilot-metrics
  endpoint;
- SHA-256, authorization, label-provenance, quarantine, group, and split-
  rationale manifest gates;
- grouped vision manifests, segmentation/calibration metrics, ONNX parity
  utilities, lazy FastAPI/ONNX/Qdrant/Ollama paths, and fail-closed tests;
- exploratory public water-table audits clearly separated from release evidence.
- bounded STAC Sentinel clipping, alignment and optical index receipts, with
  GPM Final Run samples at one native cell bound to the CMR time grid;
- per-figure provenance receipts covering data sources, columns, denominators,
  transformations, units, grouping, code hash and claim ceiling;
- RAG ingestion/retrieval contracts that require release-matched policy
  authority, effective dates and exact-scope filtering before vector search.

Not yet proven:

- target-utility authorization or the one-site raw records required for the first study;
- target-camera masks, a trained model, frozen held-out result, or Boundary F1;
- an ONNX candidate, named-profile latency/RSS benchmark, or drift study;
- approved utility SOP corpus, operator shadow pilot, or measured climate impact.

### Public-vision training gates

| Gate | Authoritative evidence | Status |
| --- | --- | --- |
| Public image/mask bundle | 1,325 MaSTr1325 pairs plus manifest and source receipt outside Git | Passed |
| Vision cleaning and visual EDA | 1,325-row `VISION_EDA.json`, zero degraded frames and nine reverse-normalized overlays | Passed |
| Human duplicate decision | 22 hash-bound contact sheets covering 63 flagged samples | Pending human review |
| Post-review bundle refreeze | Tested non-overwriting command filters only receipt-bound exclusions, rebuilds the manifest/EDA and creates a deterministic data ZIP | Code ready; no real receipt yet |
| Shared preprocessing and training commands | Unit, failure-path, notebook and package tests | Passed |
| Colab GPU visibility | Live Tesla T4 negative-path receipt | Passed |
| Model-use authorization | Executable receipt for the exact noncommercial thesis run | Passed |
| Current Colab input set | Project, data and receipt hashes verified in one runtime | - |
| Ten-image overfit | Water IoU at least 0.95 and finite, non-zero gradients | - |
| Full exploratory training | Checkpoints and report for 1,065 training images | - |
| Calibration-based selection | Per-epoch report for 131 images, early stopping and restored best epoch | - |
| Final test-role evaluation | Locked-candidate receipt for 129 images, run once after selection | - |
| Runtime candidate | ONNX parity plus measured latency and RSS on a named deployment profile | - |

`Passed` means the named evidence exists. `-` means it is not proven. The
external status receipt is `~/Desktop/hydroshield-data/colab/TRAINING_STATUS.json`.

**Short alternative:** The external image/mask bundle, model-use receipt and
revision-bound visual EDA exist. Human duplicate acceptance and current-runtime
input verification remain open; therefore overfit, training and model outputs
remain blocked.

```mermaid
flowchart LR
    accTitle: Current HydroShield public vision phase
    accDescr: MaSTr images and masks live outside the repository. Structural pairing, model-use authorization and the image-quality visual EDA receipt have passed. Human acceptance of 22 possible-duplicate groups and verification of the current project, reviewed data and authorization hashes in one Colab runtime remain open. Ten-image overfit, full exploratory training and ONNX export remain blocked.

    EXT["External MaSTr bundle<br/>1,325 image/mask pairs"] --> STRUCT["Structural audit<br/>Passed"]
    STRUCT --> EDA["Cleaning + visual EDA<br/>Passed"]
    EDA --> DUP{"22 duplicate groups<br/>accepted by human?"}
    DUP -->|No| HOLD["HOLD"]
    DUP -->|Yes| REF["Refreeze manifest, EDA<br/>and data ZIP"]
    AUTH["Pinned model-use receipt<br/>Passed"] --> HASH{"Current three hashes<br/>verified together?"}
    REF --> HASH
    HASH -->|No| HOLD
    HASH -->|Yes| OVERFIT["10-image GPU overfit"]
    OVERFIT --> TRAIN["Exploratory training<br/>then frozen diagnostics"]
```

The repository contains code, configs, fixtures and aggregate evidence. The
real vision bundle and authorization stay outside Git. The next proof is not a
new architecture: complete the accountable duplicate decision, refreeze the
bundle, verify the resulting three hashes in one runtime, then run the overfit
gate. A failed gate stops the sequence.

### Run authorization and re-authorization rule

The exact exploratory run now has an executable external receipt:

- approver identifier: `0xrav`;
- approval time: `2026-11-27T12:36:46+07:00`;
- receipt SHA-256:
  `a83110cf27f31515665fe63566239a88dd166c6c76f8b8503de031725a0a5555`;
- location: `~/Desktop/hydroshield-data/colab/RUN_AUTHORIZATION.json`.

This closes only the model-use decision for the pinned dataset, checkpoint,
evidence tier and noncommercial thesis purpose. It does not prove data
cleaning, learning, accuracy or deployability. The authorization request is
retained separately as non-executable evidence. A new request and a new receipt
are required before training if the dataset revision, model revision, terms,
purpose, evidence ceiling or approver changes. Never edit an issued receipt in
place.

Every executable receipt requires an approver identifier, an ISO-8601 approval
timestamp with an offset, and explicit acceptance of all four decisions:

1. accept the NVIDIA checkpoint's noncommercial research/evaluation terms;
2. accept the ADE20K and ImageNet pretraining provenance for this thesis run;
3. accept the exploratory no-generalization claim ceiling; and
4. confirm no product or commercial use of the resulting derivative.

The statement for a new or changed run is:

> I approve the noncommercial thesis-only exploratory training run using
> `nvidia/segformer-b0-finetuned-ade-512-512` at revision
> `489d5cd81a0b59fab9b7ea758d3548ebe99677da`. I accept its NVIDIA
> research/evaluation-only terms, ADE20K/ImageNet provenance, the
> no-generalization claim ceiling, and no product or commercial use of the
> resulting derivative. Approved by: `<name>`.

After that statement, issue a new receipt to a new output path and upload only
that `RUN_AUTHORIZATION.json`; do not upload another notebook. The command
shape is:

```bash
hydroshield-issue-run-authorization \
  --request ~/Desktop/hydroshield-data/colab/RUN_AUTHORIZATION.request.json \
  --output ~/Desktop/hydroshield-data/colab/next-run/RUN_AUTHORIZATION.json \
  --approved-by '<name from the explicit approval>' \
  --approved-at '<ISO-8601 timestamp with offset>' \
  --accept-nvidia-noncommercial-research-or-evaluation-terms \
  --accept-ade20k-and-imagenet-pretraining-provenance-for-this-thesis-run \
  --accept-no-generalization-claim-ceiling \
  --confirm-no-product-or-commercial-use-of-resulting-derivative
```

The command refuses blank identity/time fields, missing decision flags,
in-place request edits and overwriting an existing receipt. Do not rerun it for
the already authorized unchanged experiment.

The canonical training sequence is:

1. validate GPU, input hashes, receipt, manifest and claim ceiling;
2. run the 10-image, 50-epoch overfit gate without augmentation;
3. if and only if that gate passes, train the 1,065-image exploratory split;
4. select on the 131-image calibration role with versioned Boundary-F1 early
   stopping while keeping the test role sealed;
5. lock the candidate, evaluate the 129-image test role once and retain the
   exploratory claim ceiling;
6. export the unpromoted ONNX candidate, prove PyTorch/ONNX parity, then measure
   latency and RSS on the named deployment profile; and
7. consider one-change-at-a-time SDF boundary-loss or teacher-label ablations
   only after the supervised baseline exists.

This experiment is supervised binary semantic segmentation using two-class
cross-entropy plus soft Dice and AdamW. Water IoU and three-pixel Boundary F1
are evaluation metrics, not reinforcement-learning rewards. AutoLabeler may
rank whole images for human review, but it cannot create or approve pixel masks.
Reinforcement learning is not an implemented or required baseline component.

## Data decision

The included Kaggle Water Potability table (3,276 rows) is an exploratory proxy
only. Its row-stratified average precision of 0.5831 is not release evidence:
the source lacks station, timestamp, unit, analytical method, grouping, and
label-provenance fields. The Brisbane/Clear Lake environmental files, BATADAL
security telemetry, and open marine imagery answer different questions and must
not be merged into one drinking-water model. The source-by-source labels,
learning roles, metrics and exclusions are recorded in the
[dataset and learning inventory](DATASETS.md).

Before training, request the permissioned raw sensor, SCADA, laboratory,
incident/acknowledgement, policy, climate, and optional camera packages described
in [`docs/DATA_REQUEST_AND_PILOT_PROTOCOL.md`](DATA_REQUEST_AND_PILOT_PROTOCOL.md).
There is no honest universal row count: independent sites/events, seasonal and
failure coverage, missingness, label agreement, and learning curves determine
sufficiency.

### Stakeholder-to-thesis data flow

**Short alternative:** Current public proxy data supports provenance checks,
cleaning, scatterplots and CPU baselines only. It cannot enter product release.
The product path starts after a utility owner authorizes native data and its
meaning; it then proceeds through contracts, grouped evaluation, optional model
refinement, signed release, operator review and frozen pilot outcomes.

```mermaid
flowchart LR
    accTitle: HydroShield stakeholder-to-thesis data flow
    accDescr: The public proxy branch records the source, version, declared license and checksum, then performs a structural audit, deterministic canonicalization, missingness reporting, pairwise-complete scatterplots and row-stratified CPU baselines. That branch terminates at exploratory evidence. The product branch begins with stakeholder discovery and written utility data-owner authorization. Native data and dictionaries pass immutable preservation, source contracts and quarantine, station-device-event grouping and target EDA. A transparent baseline precedes optional error-driven model refinement. Grouped evaluation and a Mac benchmark feed a signed release. The local service routes scoped evidence to an operator, whose frozen acknowledgement and disposition records produce thesis outcomes.

    QUESTION["Operator decision + thesis outcomes"] --> OWNER["Stakeholder discovery<br/>sponsor, operator, data owner"]
    OWNER --> AUTH{"Written authorization<br/>+ dictionaries?"}
    AUTH -->|No| HOLD["HOLD<br/>no target model or product claim"]

    PUBLIC["Public proxy<br/>URI + version + license + hash"] --> AUDIT["Audit + canonicalize<br/>preserve missingness"]
    AUDIT --> EDA["EDA<br/>summaries + scatterplots"]
    EDA --> PROXY["CPU baselines<br/>EXPLORATORY ONLY"]
    PROXY -. "improves questions, not release evidence" .-> OWNER

    AUTH -->|Yes| TARGET["Native target exports<br/>+ owner-approved meaning"]
    TARGET --> CONTRACT["Preserve + contracts<br/>accepted / quarantine"]
    CONTRACT --> SPLIT["Freeze station/device/event groups<br/>before splits"]
    SPLIT --> BASE["Target EDA + transparent baseline"]
    BASE --> REFINE{"Errors justify<br/>model refinement?"}
    REFINE --> EVAL["Grouped test + calibration<br/>named-profile benchmark"]
    EVAL --> RELEASE["Signed release bundle"]
    RELEASE --> SERVICE["Fail-closed local service"]
    SERVICE --> HUMAN["Qualified operator"]
    HUMAN --> OUTCOME["Frozen time, coverage,<br/>review burden + misses"]
```

**Long description.** The upper public branch represents the only current
calculation path. It hashes and audits the Kaggle Water Potability proxy,
canonicalizes column names and types without inventing missing metadata, creates
missingness and pairwise-complete scatterplots, and evaluates three
row-stratified CPU baselines. The result is explicitly exploratory and cannot
produce a release.

The lower product branch is currently blocked at stakeholder authorization. A
utility owner must approve the scope and dictionaries before native exports are
preserved and validated. Station, device and event groups are frozen before
splitting. Target EDA and a transparent baseline precede optional model
refinement. Only grouped evaluation, calibration, a named-Mac benchmark and
human promotion can produce the signed bundle used by the local service.
Operator records—not public proxy labels—produce the thesis measures. The full
source ledger, cleaning receipt, Matplotlib method, task breakdown and current
stakeholder gaps are in
[`docs/THESIS_DATA_FLOW.md`](THESIS_DATA_FLOW.md).

### ClimateBench v2 decision

[ClimateBench v2.0](https://arxiv.org/html/2610.04558v1) is **not** the
HydroShield product benchmark. It evaluates probabilistic climate models for
regional temperature and precipitation change toward 2050 using physical,
held-out observational and out-of-distribution tests. HydroShield instead
evaluates a utility incident-review workflow using target-utility cases,
acknowledgements, adjudicated reviews and eligible station-days.

The thesis reuses its benchmark-design principles—entry gates, immutable test
boundaries, leakage declarations, out-of-distribution slices and
multidimensional reporting—but not its climate variables, simulation suite,
CRPS score, dates or thresholds. See [ADR-002](ADR-002-MINIMAL-DATA-ENGINEERING-AND-CLIMATEBENCH.md).

## Notebook and compute policy

The public-data benchmark and bounded customer discovery may proceed in
parallel. Customer discovery does not require a trained model, but it must not
request operational records or claim results. Utility data intake, operator
research and release remain blocked until separate authorization and frozen
protocols exist. Use the [phase review](PROJECT_PHASE_REVIEW.md),
[data-engineering plan](DATA_ENGINEERING_NEXT_STEPS.md) and
[operator study protocol](thesis_ops/OPERATOR_STUDY_PROTOCOL.md) for the
sequence.

The local repository is the source of truth. `.ipynb` notebooks orchestrate
tested `.py` modules and capture bounded evidence; they are not production code
and do not create GPU compute by themselves.

The tabular public-benchmark rehearsal is now a separate
`PUBLIC_DATA_REHEARSAL` study class. Its typed contract names Mendeley dataset
V1 and a still-unselected ANA station export, the six executable or pending
contracts, and the outcomes that remain reserved for a utility pilot. The
Mendeley archive is available in HydroShield-data, with a reproducible sensor
and maintenance-log audit. Run `hydroshield-public-benchmark` with
`--config configs/public_benchmark_rehearsal.yaml` and the corresponding
`--data-root` to verify the archive and check the remaining holds. See the
[public benchmark rehearsal](PUBLIC_BENCHMARK_REHEARSAL.md).

The active uploadable notebook is
[`docs/notebooks/hydroshield_colab_gpu_segmentation.ipynb`](notebooks/hydroshield_colab_gpu_segmentation.ipynb).
In Finder, open `docs`, then `notebooks`; do not upload a notebook from the
`archive` subfolder. The matching clean code package is generated as
`artifacts/colab/HydroShield-project.zip`.

There are two **logical** vision pipelines but only one GPU training notebook.
The optional AutoLabeler route ranks unlabelled whole images for human review.
It cannot supply pixel masks. A reviewed image-mask pair with provenance and a
real dependency group enters `manifest.csv`; only then does the canonical
notebook run segmentation smoke, overfit, training, calibration and export.
See the [notebook map](notebooks/README.md) for every `.ipynb` role.

- Local Mac: contract/data audits, classical baselines, small CPU/MPS smoke
  tests, thesis metrics, reports.
- Colab NVIDIA GPU, after data and model authorization: canonical public vision
  training and candidate export; Kaggle GPU is an alternate runtime.
- Edge Mac: promoted ONNX inference and local retrieval/formatting only.
- Colab TPU, NVIDIA TensorFlow/Keras and QLoRA: archived experiments, outside
  the active MVP path.

No private utility data may be uploaded to remote compute without written authorization
that names the environment, purpose, retention, and permitted outputs. See
[`ADR-001-COMPUTE-AND-NOTEBOOKS.md`](ADR-001-COMPUTE-AND-NOTEBOOKS.md).
Real manifests remain controlled run artifacts outside Git; only their schema,
examples, and frozen SHA-256 references are version-controlled.

## How to run this project

Clone the approved repository and enter it:

```bash
git clone <repo-url>
cd HydroShield
```

Create the Python 3.12 development environment and run the fixture proof:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
pytest -q
```

If the isolated advisory worker will make a live Gemini call, create a local
`.env` file in the project root. It is ignored by Git and must never enter a
notebook, browser bundle, log, or commit:

```dotenv
GEMINI_API_KEY=replace_with_your_key
```

The application does not automatically load dotenv files; source `.env` only in
the separate review-worker shell. Gemini is optional and is not used by the edge
API.

The review worker is disabled by default. `hydroshield.agentic_workflow` binds
each future review trajectory to one candidate revision and evidence-manifest
hash, checks actual tools against the role policy and fails closed when required
steps are missing. Gemini receives aggregate receipts and no tools. It may add a
hold or escalation but cannot create training permission. The optional ADK
environment is pinned separately in
[`docs/notebooks/requirements-agents.txt`](notebooks/requirements-agents.txt).

Start the health-only edge API in a second, lightweight environment:

```bash
python3.12 -m venv .venv-edge
source .venv-edge/bin/activate
python -m pip install --upgrade pip
python -m pip install -r backend/requirements-edge.txt
PYTHONPATH=src python -m uvicorn backend.app.main:app \
  --host 127.0.0.1 --port 8000
```

Then inspect `http://127.0.0.1:8000/health` and
`http://127.0.0.1:8000/ready`. Without an approved signed bundle, the correct
result is `200 NOT_READY` and `503`; analysis stays disabled. Startup does not
automatically download ONNX or Ollama weights. A first approved FastEmbed query
may fetch its configured embedding model. The local dashboard runs with
`python -m backend.intake_demo`. Follow the [dashboard setup and verification
guide](docs/INTAKE_REHEARSAL.md#build-and-inspect-the-product) to build the
browser bundle, start the integrated API and read its status indicators.

See the [technical guide](TECHNICAL_GUIDE.md) for exact environment
boundaries, endpoints, optional Gemini/Ollama setup, the two-pipeline contract,
and the evidence required to move beyond health-only mode.

## Canonical documents

- [Product requirements](PRODUCT_REQUIREMENTS.md)
- [Compact technical guide](TECHNICAL_GUIDE.md)
- [Requirements traceability](REQUIREMENTS_TRACEABILITY.md)
- [Data request and shadow-pilot protocol](DATA_REQUEST_AND_PILOT_PROTOCOL.md)
- [Thesis data flow and stakeholder plan](THESIS_DATA_FLOW.md)
- [Minimal data-engineering next steps](DATA_ENGINEERING_NEXT_STEPS.md)
- [Minimal lifecycle and ClimateBench ADR](ADR-002-MINIMAL-DATA-ENGINEERING-AND-CLIMATEBENCH.md)
- [Security, resilience and RAG ADR](ADR-003-SECURITY-RESILIENCE-AND-RAG-READINESS.md)
- [Critical two-pipeline artifact-handoff ADR](ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md)
- [Core public satellite-context ADR](ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md)
- [Public vision data and checkpoint audit](ADR-006-PUBLIC-VISION-DATA-AUDIT.md)
- [Colab GPU and AutoLabeler boundary](ADR-007-COLAB-GPU-AND-AUTOLABELER-BOUNDARY.md)
- [High-level technical execution](ADR-008-HIGH-LEVEL-TECHNICAL-EXECUTION.md)
- [Climate-action measurement and claim boundary](ADR-009-CLIMATE-ACTION-MEASUREMENT.md)
- [Colab GPU segmentation runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md)
- [Colab upload handoff](COLAB_UPLOAD_HANDOFF.md)
- [Current limitations and next steps](CURRENT_LIMITATIONS_AND_NEXT_STEPS.md)
- [Critical gaps and assumptions](CRITICAL_GAPS_AND_ASSUMPTIONS.md)
- [Riskiest assumption playbook](RISKIEST_ASSUMPTION_PLAYBOOK.md)
- [Thesis content map](content/THESIS_CONTENT_MAP.md)
- [Future operator study protocol](thesis_ops/OPERATOR_STUDY_PROTOCOL.md)
- [North Star and agentic strategy](strategy/NORTH_STAR_AND_AGENTIC_STRATEGY.md)
- [Resolved design grill](strategy/GRILL_REVIEW.md)
- [Pre-training multi-agent review](PRETRAINING_MULTI_AGENT_REVIEW.md)
- [Accessible system diagrams](../DIAGRAMS.md)
- [Research-paper sources](research/README.md)

## Repository map

```text
HydroShield/
├── README.md                 start and navigation
├── AGENTS.md                 repository rules and claim boundary
├── DIAGRAMS.md               accessible architecture and lifecycle figures
├── backend/app/              thin read-only API; no training stack
├── configs/                  versioned contracts and experiment decisions
├── src/hydroshield/          tested domain, data, evaluation and pipeline code
├── tests/                    deterministic contract and failure-path tests
├── docs/
│   ├── ADR-*.md              accepted architectural decisions
│   ├── DATA_*.md             controlled data request and execution guidance
│   ├── content/              thesis claim and chapter map
│   ├── notebooks/            thin reproducible orchestration only
│   ├── research/             source register and thesis materials
│   ├── strategy/             North Star and agent review strategy
│   └── thesis_ops/           future study protocols
├── data/                     public fixtures/examples only; target data excluded
└── artifacts/                generated local outputs; release controlled
```

New documents must be linked from this README or an existing local index. Real
utility data, real manifests and authorization records stay in an approved
external location and outside Git.

## Research basis

The scope follows EPA's multi-component water-quality surveillance and response
model, online-monitoring guidance, approved analytical-method role, and drinking-
water regulatory boundaries. Climate context follows NASA GPM's documented flood
and drought applications. Diagrams follow the W3C complex-image pattern with a
short alternative description plus a structured long description.

- [EPA Water Quality Surveillance and Response](https://www.epa.gov/waterresilience/water-quality-surveillance-and-response)
- [EPA Online Water Quality Monitoring](https://www.epa.gov/waterresilience/online-water-quality-monitoring-resources)
- [EPA drinking-water analytical methods](https://www.epa.gov/dwanalyticalmethods/learn-about-drinking-water-analytical-methods)
- [EPA National Primary Drinking Water Regulations](https://www.epa.gov/ground-water-and-drinking-water/national-primary-drinking-water-regulations)
- [NASA GPM applications](https://gpm.nasa.gov/resources/faq/how-gpm-data-used-real-world-applications)
- [ClimateBench v2.0](https://arxiv.org/html/2610.04558v1) — benchmark-design
  reference only; not HydroShield validation
- [W3C complex-image guidance](https://www.w3.org/WAI/tutorials/images/complex/)
- [Google Agent Development Kit](https://adk.dev/) - optional isolated review
  worker only; not an edge or operator dependency
- [Model Context Protocol specification](https://modelcontextprotocol.io/specification/2025-11-25) -
  typed tool boundary only; not a security or truth guarantee
- [IBM retrieval-augmented generation overview](https://www.ibm.com/think/topics/retrieval-augmented-generation) —
  practitioner background only; HydroShield's exact-scope and release gates are
  defined by ADR-003 and ADR-004
