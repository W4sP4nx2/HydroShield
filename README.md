# HydroShield

HydroShield helps a municipal water team decide whether to investigate a change in raw-water turbidity or a gap in the sensor feed. The reviewer sees the readings, their age, the rule applied and who can act next.

**Research prototype.** The intake cases are synthetic. Public sensor and satellite studies test individual methods. This repository contains no approved operational release. HydroShield cannot determine drinking-water safety or control plant equipment.

[Product workflow](#how-a-review-works) · [Local demo](#start-with-the-local-demo) · [Terminal](#try-the-two-cases-in-a-terminal) · [Data pipeline](#data-pipeline) · [Decision indicators](#decision-indicators) · [Architecture decisions](#architecture-decision-records) · [Specification](spec.md) · [MVP architecture](docs/MVP_ARCHITECTURE.md) · [Roadmap](implementation.md) · [Sources](cites/README.md)

[Release checklist and hosted architecture](docs/RELEASE_CHECKLIST.md)

## How a review works

The [product requirements](docs/PRODUCT_REQUIREMENTS.md) put the duty operator in charge of acknowledging an intake case. The supervisor owns any referral. The first pilot question is whether a qualified case gets acknowledged sooner without adding false reviews per eligible station-day. [Current evidence and open decisions](docs/PROJECT_PHASE_REVIEW.md) separate that question from the public model experiments.

| What to try | What runs | What the reviewer can change |
| --- | --- | --- |
| [Five-step dashboard](#start-with-the-local-demo) | Saved intake cases, source timestamps, satellite scores, procedure lookups and a pending review | Change the displayed evidence. No requests or state changes occur inside the tour. |
| [Local intake rehearsal](docs/INTAKE_REHEARSAL.md) | Loopback service and a local SQLite audit trail | Acknowledge a synthetic event or simulate a permitted referral. |
| [Terminal](#try-the-two-cases-in-a-terminal) and [demo API](frontend/site/worker.js) | The same read-only case handler in memory or through `POST /api/demo` | Inspect either decision. Optional advice leaves the rule result unchanged. |
| [Evidence replay](docs/LOCAL_REPLAY.md) | Public samples, a temporary Qdrant store, demonstration procedures and optional local Ollama wording | Inspect citations and save a local note. The analyst decision stays open. |

Both cases show a value above **30 NTU**. Only one qualifies. The [demo rule](backend/intake_rehearsal.py) requires two valid, scheduled readings above that example limit. At the second time slot, the latest reading must be at most two minutes old.

| Case | Evidence at decision time (UTC) | Decision and next reviewer |
| --- | --- | --- |
| `INTAKE-01` | 34 NTU at 09:00 and 38 NTU at 09:05. The feed is current. | **Review required.** The duty operator acknowledges the evidence. A supervisor can then refer it to the water-quality analyst. |
| `INTAKE-02` | 36 NTU at 10:00. The 10:05 reading is missing. The 18 NTU bench result reported at 10:05 came from a 10:00 sample. | **Evidence hold.** The supervisor can refer the feed gap to the operational technology lead. The lab result cannot fill the missing sensor slot. |

The [intake rehearsal](docs/INTAKE_REHEARSAL.md) records acknowledgements and referrals separately. Even after both simulated referrals, the operator has acknowledged only **1 of 2** registered events within 60 minutes. The held case still counts as a miss, so the cohort stays on **HOLD**. The 12-minute acknowledgement delay is fixed in the demo.

## Try the two cases in a terminal

With Node.js 20.6+ and npm, install once and run the demo locally. No API key or data folder is needed.

```sh
git clone https://github.com/W4sP4nx2/HydroShield.git
cd HydroShield
npm --prefix frontend/terminal ci --ignore-scripts
npm --prefix frontend/terminal start
```

Use `/queue` to list both cases and `/review 1` or `/review 2` to inspect the evidence. Type `/scores` for satellite and camera results, `/help` for commands and `/quit` to exit.

The [terminal](frontend/terminal/README.md) invokes the same `POST /api/demo` handler in memory. With credentials configured, adding `--advise` sends only the selected synthetic case to OpenRouter. A valid reply selects a point to inspect. It cannot change a decision.

## Start with the local demo

Use a fresh checkout with Python 3.12 and uv. Install dependencies once. `--extra full` adds the training packages, which are large. The demo alone needs `--extra demo`. [Dependencies](docs/DEPENDENCIES.md) lists every group. The build then uses bundled public and synthetic fixtures. It needs no private data, API key, model download or live provider.

```sh
uv sync --locked --extra full
uv pip install playwright
uv run --no-sync python -m hydroshield.cli.prepare_demo
```

To start the dashboard, model API and review agents together, run:

```sh
bash scripts/run_demo.sh
```

Add `--keep` to keep earlier acknowledgements. Add `--rebuild-model` to retrain the small water-sensor models from `HydroShield-data` first. Set `HYDROSHIELD_DATA_DIR` if that folder is not on the Desktop. The demo starts without it. Set `PORT` and `AGENT_PORT` to change ports.

Paste your own OpenRouter key under [Technical settings](http://127.0.0.1:8765/#settings), then run the agents there. The key stays in memory and is never saved to a file. Run `bash scripts/test_openrouter.sh` to check a key against the live service. The flood model in this demo is a signed synthetic rehearsal release, not the trained model. [Deployment, agents and SegFormer-B0 with LoRA](docs/ML_DEPLOYMENT.md) · [Water scenarios used by the Hydro chat](docs/SCENARIOS.md) · [Model results and open gaps](docs/MODEL_RESULTS.md) · [Vercel and Railway](docs/DEPLOY_VERCEL_RAILWAY.md) · [What is real, synthetic or research](docs/FEATURE_STATUS.md) · [Datasets and pipeline](docs/DATASET_DEEP_DIVE.md) · [Dependencies](docs/DEPENDENCIES.md) · [Endpoint map](docs/ENDPOINTS.md) · [How the agents talk to each other](docs/diagram.md) · [Product walkthrough](docs/WALKTHROUGH.md) · [Review flow in three engines](docs/AGENT_ENGINES.md) · [Real AI test results](docs/LIVE_AI_RESULTS.md) · [Use it from another AI app](docs/MCP_AGENTS.md) · [Compact features](docs/COMPACT_FEATURES.md) · [YOLO11n-seg adapter](docs/ADR-021-YOLO11N-SEG-WATER-SEGMENTATION.md)

### AI keys in a .env file

You can keep your own AI keys in a file instead of pasting one each time. Git, Docker and the Vercel build leave this file out.

```sh
cp -n .env.example .env
chmod 600 .env
```

Open `.env` in an editor and fill in `OPENROUTER_API_KEY`, `GEMINI_API_KEY` or `GROQ_API_KEY`. Then start the demo again. It prints the names that are set, never the keys.

A key you paste on the page is used first, then the one in your environment or `.env`, then the fixed rules. With more than one key, set `HYDROSHIELD_AI_PROVIDER` to `openrouter`, `gemini` or `groq`. A public site ignores these keys unless you [turn that on](docs/DEPLOY_VERCEL_RAILWAY.md).

To stop a key from being committed, install [gitleaks](https://github.com/gitleaks/gitleaks) and turn on the check once:

```sh
git config core.hooksPath .githooks
```

Open `outputs/HydroShield-product-demo.html` for the saved examples. In **Indicators → Overview**, expand **How a case is checked**. The [five steps](src/hydroshield/cli/pipeline_tour.html) cover the intake rule, source matching, model evaluation, procedure lookup and human review.

For the optional **two-replica trial**, open the [local services walkthrough](docs/ADR-024-LOCAL-REPLICAS.md). It runs alongside the demo on [port 8870](http://localhost:8870/#system) with isolated PostgreSQL, Redis and worker processes.

For interactive acknowledgements and simulated handoffs, run the loopback server from the project root and open the [local dashboard](http://127.0.0.1:8765/). Keep it on loopback. For an offline walkthrough, leave live gauge refresh and remote advice off.

```sh
mkdir -p tmp
export HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT=outputs/HydroShield-public-study-v5.json
export HYDROSHIELD_SHARED_REVIEW_SUMMARY=outputs/Station-replay/shared/summary.json
uv run --no-sync python -m backend.intake_demo --port 8765 --state tmp/intake-demo.sqlite3 --edge-api
```

In **Overview**, select **Review and acknowledge** for `INTAKE-01`. Use a demo alias, confirm the evidence and acknowledge. Select **Duty supervisor** to approve the simulated handoff. Return to **Indicators**, open **Review feed issue** for `INTAKE-02` and use the supervisor role to refer the gap. Check **Pilot cohort** after both referrals. The terminal and hosted queue are read-only.

The [hosted demo](frontend/site/worker.js) exposes one product API, `POST /api/demo`. It accepts `demo` and `review` actions. A server-side OpenRouter Decisions call can select an evidence item for a signed-in reviewer. The fixed rule determines the case status. The local dashboard and the worker run independently.

## Data pipeline

The local demo uses fixtures. In the proposed pilot, **Pipeline A** prepares and evaluates evidence offline. **Pipeline B** reviews a case against a verified release. An experiment cannot update the service directly. The [handoff decision](docs/ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md) defines what may cross that boundary.

```mermaid
flowchart TB
    accTitle: HydroShield data pipeline and human review
    accDescr: Offline evaluation produces a candidate. An approved signed bundle is the only handoff to the local service. The service checks sensor and lab evidence. Missing readings lead to a feed check. Qualified cases can include scoped procedures. Humans decide on referrals and record outcomes.
    A["A · Audit sources and freeze data splits"] --> C{"Approved?"}
    B["Compare candidates with baselines"] --> C
    R["Review scope and runtime with a human"] --> C
    C -->|No| D["Keep candidate offline"]
    C -->|Yes| E["Sign and verify release bundle"]
    E --> F["B · Check schedule, scope and freshness"]
    S["Sensor, SCADA and lab records"] --> F
    F -->|Missing or stale| G["Hold for a feed check"]
    F -->|Qualifies| H["Review readings and eligible procedures"]
    F -->|Normal| N["Record result"]
    G --> I["Human review and any referral"]
    H --> I
    I --> J["Measure coverage, misses and workload"]
    classDef hold fill:#fff3d9,stroke:#a86012,color:#663c05
    classDef pass fill:#dcf7ef,stroke:#087966,color:#004c42
    classDef review fill:#e2f0ff,stroke:#3377b0,color:#153e62
    class D,G hold
    class E,H pass
    class I,J review
```

1. **Pipeline A · Prepare evidence.** Check permission, source hashes, units, times and missing records. Keep related images and events in one split. Compare simple rules with trained candidates on held-out data. The [data catalog](docs/DATASETS.md) distinguishes training labels from public context.
2. **Release decision.** Package the approved detector, evaluation, calibration, policy snapshot, scope and runtime profile in a [signed bundle](src/hydroshield/release_bundle.py). The service verifies the bundle before enabling analysis. A failed check blocks analysis.
3. **Pipeline B · Review a case.** Check the station, schedule, units and freshness. Sensor readings drive the intake rule. Read-only SCADA records show whether the feed is current. Keep lab collection and reporting times separate. Verify location, timing and coverage before attaching any imagery.
4. **Record the outcome.** Preserve the evidence, acknowledgement, disposition and any approved referral. Keep held and unacknowledged events in the comparison. Any use of outcomes for training requires a new, authorized data revision.

### From measurements to model inputs

| Stage | Check before proceeding | Evidence retained |
| --- | --- | --- |
| [Ingest](docs/DATASETS.md) | Identify the source, permitted use, units, station or footprint, acquisition time and revision. Preserve the original bytes. | Source ID, checksum, licence, original clock and conversion to UTC. |
| [Clean and label](src/hydroshield/pipelines/sen1_optical.py) | Match scene, grid and hand label. Ignore invalid cells. Keep missing gauge slots and distinguish collection time from availability. | Included and excluded rows with reasons, usable area and label definition. |
| [Align](docs/ADR-017-LOCAL-MULTISOURCE-REPLAY.md) | Confirm location, clock, coverage and camera view before treating observations as one event. A shared date alone is insufficient. | Separate source clocks and an explicit match or exclusion. Unrelated samples remain separate. |
| [Split and fit](src/hydroshield/cli/train_sen1.py) | Check duplicate images and overlapping geography before grouping by event. Fit on training observations and select a checkpoint on validation only. | Frozen split manifest, preprocessing, seed, adapters and model hashes. |
| [Evaluate](src/hydroshield/cli/score_sen1.py) | Score held-out events once with the same valid pixels and fixed controls. For time series, use only earlier observations and compare at equal review counts. | Pixel errors, boundary scores, misses, unknown outcomes and workload under the appropriate protocol. |

**Which LoRA run?** The [optical trial](#what-the-satellite-experiment-found) used a rank-8 SegFormer-B0 adapter for water pixels. The [rise study](#historical-forecasts) used rank-2 adapters on small sensor networks for 30-minute and two-hour crossings. The [camera experiment](#what-the-camera-baseline-measures) still awaits duplicate decisions. None of their scores measures how quickly an operator acknowledges an event.

### Check a paired workflow locally

The [replay builder](src/hydroshield/cli/run_intake_replay.py) reads six evidence tables covering raw readings, the rule in force, verified events, first acknowledgements, an adjudicated review log and an eligible-day calendar. Include routine days. Missing review coverage leaves the false-review rate unknown. The [comparison](src/hydroshield/cli/compare_intake_workflows.py) requires both workflows to share the same input cohort.

To check the comparison after local setup, run the two bundled synthetic files from the repository root.

```sh
work=$(mktemp -d)
uv run --no-sync python -m hydroshield.cli.compare_intake_workflows \
  configs/mt_crosby_existing_workflow.synthetic.json \
  configs/mt_crosby_hydroshield.synthetic.json \
  --output "$work/paired.json"
cat "$work/paired.json"
```

The [expected result](tests/test_intake_comparison.py) is `READY_FOR_HUMAN_REVIEW` for four synthetic verified cases over six eligible station-days. Only one case has on-time acknowledgements in both workflows. This fixture is separate from the dashboard’s eight-case study. It supplies no Seqwater field results.

### What the local evidence search can do

For retrieval-augmented generation (RAG), the [LangChain adapter](src/hydroshield/agents/langchain.py) can call `POST /v1/evidence/search` on the [local service](docs/ARCHITECTURE.md). The service checks the released basin, jurisdiction, policy IDs and effective date before Qdrant ranks eligible text. It [validates the matches](backend/app/rag/retrieval.py) again before returning them.

The edge server mounts this route at `/edge/v1/evidence/search` when launched with `--edge-api`. The [recorded lookup](tests/run_langchain_walkthrough.py) returns `sop-1` for the permitted request, an empty list before the effective date and HTTP 403 for the wrong basin. The adapter rejects a write instruction before sending it. Search works without a language model. In a [separate replay](docs/LOCAL_REPLAY.md), Ollama can format a cited instruction. A timeout or failed citation check leaves the retrieved excerpt available for human review.

### When the three observations really match

The original [multisource demonstration](src/hydroshield/pipelines/local_review.py) deliberately uses separate locations. A subsequent **local research example at Old River, California** used one USGS station (11313405). For each Sentinel-2 acquisition, it selected the latest preceding camera frame and approved FNU measurement within five minutes. The satellite tile XML confirmed all 15 development and validation matches. The camera footprint and historical delivery times still need verification.

The 12-date exploratory regression used gauge history and two image color measurements. On three later dates, mean absolute error was 0.268 FNU for all three inputs, 0.264 for gauge plus satellite and 0.300 for carrying forward the latest gauge reading. The camera provided no consistent gain. A separate 15 October replay excluded the pending September case from its 11-date history. Qdrant retrieved three earlier views and an eligible instruction. Ollama quoted the instruction and citation exactly. The numerical forecast was saved before the later observation was scored. Human review remains pending.

The matched study, weights and review receipts live outside the source checkout. The fixture build reproduces the five-step tour. It does not train a model or reproduce those station records. [Research constraints](docs/ADR-019-SEGFORMER-OPTICAL-TRAINING.md) keep satellite segmentation, turbidity prediction and operator decisions separate.

## Decision indicators

### Intake and pilot decisions

The [two-case rehearsal](docs/INTAKE_REHEARSAL.md) asks whether the right person receives each case. **Indicators → Pilot results** compares two workflows on a different set of eight synthetic cases. Select **Matched cohort** to see why meeting the 25% median-time hypothesis still gives **HOLD**.

| Indicator | Baseline | Simulated pilot |
| --- | ---: | ---: |
| Cases acknowledged by the deadline | 8 of 8 | 4 of 8 |
| 90th percentile time for cases acknowledged by the deadline | 48.3 min | 49.2 min |
| Missed events | 0 | 2 |
| False reviews per 12 eligible station-days | 1 | 3 |

The dashboard [blocks comparison and export](tests/test_intake_demo_browser.py) when the two case lists differ. For a [field pilot](docs/DATA_REQUEST_AND_PILOT_PROTOCOL.md), measure paired acknowledgement times and total and false reviews per eligible station-day against the utility’s current workflow. Agree on a workload limit with the operator. Suspend the trial if evidence loses its provenance, records cross an approved boundary or workload exceeds that limit.

### Historical forecasts

**Indicators → Turbidity replay** uses a research cutoff of **60.3 FNU**. The targets are sensor rises, separate from the synthetic 30 NTU intake rule. At Hackberry Bay in 2025, 310 rises were reachable within two hours. These views use equal monthly review counts per method and zero simulated delivery delay.

| Dashboard view | How review slots work | Reviews per method | Timely warnings from LoRA | Timely warnings from current turbidity |
| --- | --- | ---: | ---: | ---: |
| [Review timing](docs/PUBLIC_INDICATOR_PIPELINE.md) | Each forecast horizon has its own daily slot | 137 | 68 | 70 |
| [One daily review](tests/fixtures/public/Station-replay/shared/metrics.csv) | Both horizons share one slot per UTC day | 140 | 66 | 72 |

Each row shows the two-hour result. The 30-minute and two-hour windows can include the same rise. Do not add the two horizons together.

### Public research indicators

The [dashboard snapshot](tests/fixtures/public/HydroShield-public-study-v5.json) calls for independent review (`REQUEST_INDEPENDENT_REVIEW`). The [reader](src/hydroshield/public_indicator_receipt.py) verifies the file hash and keeps the three studies separate.

| Study | Recorded indicator | Decision |
| --- | --- | --- |
| Blumenau, Brazil · 12 October 2023 local day | 69.225 mm of NASA IMERG rainfall in one grid cell across 48 half-hours. The municipal record reports 10.76 m without a peak timestamp. | **Hold flood extent validation.** The study lacks same-day imagery and an independent flood outline. |
| Western Lake Erie · Chlorophyll-a | Field data plus imagery reached 67.3% average precision on 16 held-out samples. A constant score reached 68.8%. | **Hold for replication.** Expand the independent sample before relying on imagery to prioritize visits. |
| GEOID-Flood · Satellite floodwater | The radar rule averaged 25.8% floodwater intersection over union (IoU) across eight events and 32 tiles. | **Research baseline.** Compare on independent events with time-matched imagery. This measures floodwater, a different target from the open-water study below. |

## What the satellite experiment found

The [optical pipeline](src/hydroshield/pipelines/sen1_optical.py) paired Copernicus Sentinel-2 Level-1C imagery with hand labels from Sen1Floods11. Of 232 chips, 15 fell below 50% valid coverage. The training split kept 85 from India and Pakistan. Validation used 65 from Paraguay. The published NVIDIA SegFormer-B0 weights initialized the RGB model. The adapter and decoder completed 176 supervised updates with the original encoder frozen. Model selection used Paraguay alone.

On 67 test chips from one US flood event, the simple MNDWI water index scored **76.54% water IoU**. The RGB decoder scored **18.46%** and the SegFormer-B0 LoRA candidate **17.14%**. Mean boundary F1 was 83.62% for MNDWI and 10.23% for LoRA. The trained candidate remains offline. This study measures visible water on one event. It cannot establish accuracy in Brazil or detect contamination.

Read the [experiment and limitations](docs/SATELLITE_EVALUATION.md) or verify the aggregate counts and hashes using Python 3.12 from the repository root. This check needs no weights or imagery.

```sh
PYTHONPATH=src python3 -m hydroshield.evaluation.optical_report
```

## What the camera baseline measures

The frozen **NVIDIA SegFormer-B0 ADE20K** checkpoint generates a water mask for each RGB image. The [scoring report](docs/BASELINE.md) describes its conversion to two labels, both confusion matrices and the exact local replay command.

| Evaluation | Pixel accuracy | Water IoU | Water F1 | Water recall |
| --- | ---: | ---: | ---: | ---: |
| One Lake St. Moritz image | 54.57% | 5.67% | 10.73% | 9.85% |
| Pooled pixels from 2,096 frames | 66.60% | 30.27% | 46.48% | 40.95% |

The example belongs to the pooled set. An always non-water rule already achieves 64.59% pooled accuracy. The next experiment needs independent cameras, seasons and annotations. The [supervised MaSTr1325 run](docs/MASTR1325_DUPLICATE_REVIEW_GATE.md) awaits human review of 22 groups covering 63 images, followed by a frozen split and run authorization.

## Architecture decision records

The architecture decision records (ADRs) below include two proposals, research protocols and accepted design decisions. A study protocol sets the comparison rules. Approval to serve a model requires a separate review.

**Which decision applies now?** ADR-005 replaces the earlier satellite deferral in ADR-003. The access and retrieval controls in ADR-003 still apply. ADR-011 replaces fixed-device assumptions in ADR-001, ADR-003 and ADR-004 while retaining signed handoff. ADR-018 governs the shared daily limit even though the frozen protocol retains its earlier working number. ADR-019 covers optical training only.

| Decision | Effect on the MVP |
| --- | --- |
| [ADR-004](docs/ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md) and [ADR-011](docs/ADR-011-DEPLOYMENT-PROFILES-AND-GOVERNED-AGENTS.md) · Release and runtime | Only an approved, signed bundle crosses from research to the service. Measure latency, memory and recovery on the named deployment profile. The development Mac is one test environment. |
| [ADR-005](docs/ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md) and [ADR-017](docs/ADR-017-LOCAL-MULTISOURCE-REPLAY.md) · Environmental evidence | Preserve acquisition dates, quality and location. The local replay exercises retrieval using separate public samples and synthetic procedures. It cannot establish a common incident. |
| [ADR-022](docs/ADR-022-AGENT-RECORDS-AND-SEARCH-STORE.md) · Agent records and search | Records stay in SQL and scenario search stays in Qdrant. No agent can edit a record. |
| [ADR-023](docs/ADR-023-SIGN-IN-TOKENS-AND-SESSIONS.md) · Sign-in | A ten-minute signed token and a session on the server. One demo account for each role, without a password. |
| [ADR-024](docs/ADR-024-LOCAL-REPLICAS.md) · Replicated trial | Two dashboard and agent pairs share signed sessions and receipts. Workers process registered samples. |
| [ADR-027](docs/ADR-027-AGENT-SWARM.md) · Agent swarm | A planner gives searches to specialist agents. Others reason, write and check. Code sets the tools, the limits and the holds. |
| [ADR-012](docs/ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md) and [ADR-013](docs/ADR-013-ADVISORY-PROVIDERS-AND-TRAINING-GATES.md) · Vision and review | Resolve camera duplicates before supervised training. Python checks remain authoritative. Optional frameworks and providers cannot authorize a run or approve a case. |
| [ADR-015](docs/ADR-015-USGS-RISE-STUDY.md), [ADR-016](docs/ADR-016-EXTERNAL-RISE-REPLAY.md) and [ADR-018](docs/ADR-018-SHARED-REVIEW-CAP.md) · Forecast workload | Freeze the rise definition at Empire Waterway, replay it at Hackberry Bay and test the shared daily cap separately from the per-horizon trials. |
| [ADR-019](docs/ADR-019-SEGFORMER-OPTICAL-TRAINING.md) · Optical model | Separate flood events across training, validation and test. Require improvement over the best control on both water IoU and boundary F1 before further evaluation. Serving stays disabled. |

<details>
<summary>Compute, evidence controls and proposals · ADR-001–003, 006–010 and 014</summary>

- [ADR-001](docs/ADR-001-COMPUTE-AND-NOTEBOOKS.md) covers local development and notebooks. ADR-011 replaces the fixed-device assumption.
- [ADR-002](docs/ADR-002-MINIMAL-DATA-ENGINEERING-AND-CLIMATEBENCH.md) defines the data lifecycle and the role of ClimateBench. [ADR-003](docs/ADR-003-SECURITY-RESILIENCE-AND-RAG-READINESS.md) covers service resilience and retrieval controls.
- [ADR-006](docs/ADR-006-PUBLIC-VISION-DATA-AUDIT.md) records the completed image audit. Grouped training still needs its own approval. [ADR-007](docs/ADR-007-COLAB-GPU-AND-AUTOLABELER-BOUNDARY.md) defines the exploratory GPU and assisted-labeling boundaries.
- [ADR-008](docs/ADR-008-HIGH-LEVEL-TECHNICAL-EXECUTION.md) and [ADR-009](docs/ADR-009-CLIMATE-ACTION-MEASUREMENT.md) are proposals for technical execution and climate-impact measurement.
- [ADR-010](docs/ADR-010-EXECUTIVE-AGENT-RESEARCH-SANDBOX.md) isolates offline agent research. Its benchmark protocol remains a draft. [ADR-014](docs/ADR-014-LEAKDB-NETWORK-TRANSFER.md) studies hydraulic anomaly transfer on simulated networks.

</details>

[System diagrams](DIAGRAMS.md) · [API and retrieval contracts](docs/ARCHITECTURE.md) · [Release checks](docs/QA_RELEASE_ROADMAP.md)

## Where the code lives

| Component | Starting point |
| --- | --- |
| Segmentation, prototypes and voting | [models](src/hydroshield/models), [camera training](src/hydroshield/pipelines/train_segformer_mvp.py) and [satellite training](src/hydroshield/cli/train_sen1.py) |
| Input processing, alignment and replay | [pipelines](src/hydroshield/pipelines) and [case rules](src/hydroshield/case_engine.py) |
| Metrics and validation | [evaluation](src/hydroshield/evaluation) and [one-image scoring](src/hydroshield/cli/score_frame.py) |
| Typed review, LangChain, LangGraph and optional ADK | [agents](src/hydroshield/agents), [LangChain adapters](src/hydroshield/agents/langchain.py) and [workflow](src/hydroshield/agents/graph.py) |
| Service setup and access checks | [app factory](backend/app/main.py), [services](backend/app/services.py) and [API modules](backend/app/api) |
| Local retrieval and cited wording | [evidence routes](backend/app/api/evidence.py), [release and scope filtering](backend/app/rag/retrieval.py) and [Qdrant and Ollama](backend/app/rag) |
| Synthetic review clients | [Single demo handler](frontend/site/worker.js) and [TypeScript commands](frontend/terminal/src/commands.ts) |
| Human review and audit | [review routes](backend/app/api/reviews.py) and [dashboard](frontend/demo) |
| Contracts, tests and provenance | [configs](configs), [tests](tests), [public replay fixtures](tests/fixtures/public) and [sources](docs/research/RESEARCH_SOURCES.md) |

## Verify a checkout

Run the fixture preparation command above first. Install Chromium for the browser suite or set `HYDROSHIELD_CHROMIUM_PATH` to an existing compatible executable. The worker checks use Node.js alone. Install the terminal dependencies as shown above for the TypeScript checks.

```sh
uv run --no-sync playwright install chromium
uv run --no-sync pytest -q -rs
npm --prefix frontend test
npm --prefix frontend audit
npm --prefix frontend/terminal run check
npm --prefix frontend/terminal test
```

The optional Google ADK, Keras, upstream research archives and local image galleries have separate requirements. Pytest lists unmet prerequisites with `-rs`. See the [local replay guide](docs/LOCAL_REPLAY.md) for the image checks. The [edge dependency lock](backend/requirements-edge.lock.txt) is separate from training and framework experiments.

## Local files and release status

Keep three sibling folders. Only `HydroShield/` contains repository source. `HydroShield-data/` holds imagery, masks, weights, manifests and local score outputs. `HydroShield-PDF/` holds reports and classroom documents. The [paper builders](docs/research/README.md) write outside the repository. Keep local secrets, protected records, generated HTML, databases and snapshots out of version control.

This source package carries no operational release or training authorization. See [review requirements](docs/QA_RELEASE_ROADMAP.md), [contribution guidance](CONTRIBUTING.md) and [project rules](AGENTS.md) before proposing a release.

## Languages

The demo has a switch for English, Brazilian Portuguese and Thai beside the bell. The text lives in `en.json`, `pt-BR.json`
and `th.json` in `frontend/demo/i18n/`. It needs no extra package and no font download: Thai uses the fonts of your device. The
Portuguese and Thai texts were drafted by machine and **need review by a native speaker**. Research pages, scenarios, policies and
sources stay in English, which is the source of truth. A language never changes a case, a hold or a decision.
