# HydroShield

HydroShield helps a water operator investigate unusual raw-water readings. The demo shows two synthetic cases. Two scheduled high readings qualify for review. A missing reading holds the other case for a feed check. The reviewer can inspect the timestamps, the rule, the supporting evidence and the proposed handoff.

**Research prototype.** A camera mask estimates visible surface water. It cannot establish contamination, potability or a safe treatment action. A qualified human retains every operational decision.

[MVP architecture](docs/MVP_ARCHITECTURE.md) · [Diagrams](DIAGRAMS.md) · [API and RAG](docs/ARCHITECTURE.md) · [Roadmap](implementation.md) · [Evidence and citations](cites/README.md) · [Data catalog](docs/DATASETS.md) · [YOLO11n-seg adapter](docs/ADR-020-YOLO11N-SEG-WATER-SEGMENTATION.md) · [Vercel & Railway deploy](docs/DEPLOY_VERCEL_RAILWAY.md)

## Try the two cases in a terminal

With Node.js 20.6+ and npm, install once and run the demo locally. No API key or data folder is needed.

```sh
git clone https://github.com/W4sP4nx2/HydroShield.git
cd HydroShield
npm --prefix frontend/terminal ci --ignore-scripts
npm --prefix frontend/terminal start
```

Start with `/queue`. Use `/review 1` to check why two high readings qualify for review. Use `/review 2` to see why the missing 10:05 sample holds the case even though a lab result exists. Type `/scores` for separate satellite and camera results, `/help` for commands and `/quit` to exit.

The [terminal](frontend/terminal/README.md) invokes the same `POST /api/demo` handler in memory. Only a reviewer who explicitly adds `--advise` with configured credentials sends a fixed synthetic case to OpenRouter. A valid reply selects a point to inspect. It cannot change a decision.

## How a review works

1. **Check the reading.** The [case rules](src/hydroshield/case_engine.py) use the site, timestamp, unit and quality. Missing evidence is a reason to check the feed.
2. **Inspect the supporting evidence.** In a separate [local replay](docs/LOCAL_REPLAY.md), Qdrant retrieves eligible procedures. Ollama can draft cited wording. The reviewer can inspect the source if generation fails. Satellite or camera observations need a matching place and time to provide context.
3. **Keep the human decision separate.** The demo ends with the next reviewer. A field pilot needs approved records, a named operator and comparison with the current process. See the [pilot protocol](docs/DATA_REQUEST_AND_PILOT_PROTOCOL.md).

## Start with the local demo

Use a fresh checkout with Python 3.12 and uv. Install dependencies once. The build then uses bundled public and synthetic fixtures. It needs no private data, API key, model download or live provider.

```sh
uv sync --locked --extra dev --extra geo
uv pip install -r backend/requirements-edge.txt -r backend/requirements-agent-research.txt playwright "pyarrow>=18,<27"
uv run --no-sync python -m hydroshield.cli.prepare_demo
```

Open `outputs/HydroShield-product-demo.html` for the offline dashboard. Expand the [pipeline walkthrough](src/hydroshield/cli/pipeline_tour.html) to inspect matched observations, model comparisons, procedure search and the human handoff. Its examples run locally. For the interactive local replay, run the following from the project root and visit [the dashboard](http://127.0.0.1:8765/). Keep the server on loopback. Live gauge requests are optional.

```sh
mkdir -p tmp
export HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT=outputs/HydroShield-public-study-v5.json
export HYDROSHIELD_SHARED_REVIEW_SUMMARY=outputs/Station-replay/shared/summary.json
uv run --no-sync python -m backend.intake_demo --port 8765 --state tmp/intake-demo.sqlite3 --edge-api
```

The [demo worker source](frontend/site/worker.js) provides one product API, `POST /api/demo`. It accepts `demo` and `review` actions. A server-side OpenRouter Decisions call can select an evidence item for a signed-in reviewer. The fixed rule determines the case status. The local dashboard and the worker run independently.

## What the satellite experiment found

On 67 test chips from one US flood event, the simple MNDWI water index scored **76.54% water IoU**. The RGB decoder scored **18.46%** and the SegFormer-B0 LoRA candidate **17.14%**. The trained candidate remains offline. This study measures visible water on one event. It cannot establish accuracy in Brazil or detect contamination.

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

## Where the code lives

| Component | Starting point |
| --- | --- |
| Segmentation, prototypes and voting | [models](src/hydroshield/models) and [training pipeline](src/hydroshield/pipelines/train_segformer_mvp.py) |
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
