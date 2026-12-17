# Machine learning project documentation: deployment

HydroShield runs today as a prototype on synthetic cases, locally and as a public demo. The trained flood model appears as research evidence only and makes no decisions, because it lost to a simple water index on a flood it had not seen. The service around it is built and tested with a generated test model, which the demo labels as synthetic.

## 1. Overview

One command starts the prototype: `bash scripts/run_demo.sh`.

| Part | What it does | Address |
| --- | --- | --- |
| Dashboard and model API (FastAPI) | Shows cases, serves the ONNX model, forwards agent requests | `127.0.0.1:8765` |
| Review agents (Flask) | Runs the agents and calls OpenRouter, Gemini or Groq | `127.0.0.1:8790` |

The steps from training to use are:

1. Train on flood events from some countries and test on a different country.
2. Compare with simple methods. Stop if the model does not win.
3. Merge the LoRA weights, export to ONNX and check that both versions give the same output.
4. Sign a release that lists the hash of every file. The API refuses anything else.
5. Serve predictions as evidence. A person makes every decision.

The satellite model stopped at step 2. The camera model is waiting for a person to review 22 groups of possible duplicate images.

### How the agents support a decision

```mermaid
flowchart TD
    accTitle: HydroShield agent review
    accDescr: Fixed rules and the model status feed a triage agent and a challenger agent that use OpenRouter, Gemini or Groq. Local checks validate their answers. A person approves or rejects.
    S["Intake sensors and lab result"] --> E["Evidence agent<br/>fixed rules"]
    F["FastAPI model service"] -->|A2A| V["Vision agent<br/>model status"]
    E --> T["Triage agent<br/>OpenRouter, Gemini or Groq"]
    V --> T
    T --> K["Local check<br/>allowed step, real citations"]
    K -->|valid| C["Challenger agent<br/>OpenRouter, Gemini or Groq"]
    K -->|invalid or offline| R["Fixed rule decides"]
    C --> H["Person approves or rejects"]
    R --> H
```

In words: rules read the sensors and list the facts. The triage agent picks one permitted next step and cites facts for it. Local code rejects any other step or an invented citation. The challenger agent can add a hold but cannot remove one. It runs when a case is on hold, when its sources disagree, or when triage asks. If the AI provider fails, the fixed rule decides. A person always has the last word.

| Agent | Uses AI | Can it change the outcome? |
| --- | --- | --- |
| Evidence | No | Sets which steps are permitted |
| Vision | No | Reports whether the camera model may be used |
| Satellite | No | Runs the trained SegFormer model on an example scene. The scene always stays on hold |
| Triage | Yes | Chooses between the permitted steps |
| Challenger | Yes | Can add a hold only |
| Review coordinator | No | Plans the review, collects the result and waits for a person |

Each agent has an A2A card at `/agents/<name>/.well-known/agent-card.json` and accepts messages at `/agents/<name>/message:send`. The vision agent makes a network A2A call to FastAPI. The coordinator calls the other agents inside the Flask process.

The review runs as a [LangGraph flow](WALKTHROUGH.md#the-review-as-a-langgraph-flow) in `backend/agents/flow.py`.

OpenRouter replaces the optional local Ollama step in this review. The older Ollama code for procedure search is still in FastAPI and is off by default.

### How SegFormer-B0 with LoRA learns to segment water

Semantic segmentation labels every pixel. Here the labels are water and not water.

1. **Start from a trained model.** SegFormer-B0 was published by NVIDIA and trained on ADE20K, a set of everyday scenes. Its encoder turns an image into features at four scales. Its decoder combines them into a label for each pixel.
2. **Freeze the encoder.** Its original weights do not change. This keeps general visual knowledge and reduces overfitting on 85 training images.
3. **Add LoRA.** Attention layers use query and value matrices to decide which parts of the image matter to each other. For each such matrix `W`, training learns two small matrices, `A` and `B`. The layer then uses `W + 2·B·A`. `B` starts at zero, so training starts from the published encoder.
4. **Train a new decoder** for the two classes.
5. **Merge.** `2·B·A` is added into `W`, so the final model is a normal SegFormer with no extra cost when predicting.

| Setting | Value |
| --- | --- |
| LoRA | Rank 8, scale 2, on 16 query and value projections |
| Trained weights | 32,768 in LoRA and 395,266 in the decoder |
| Input | Sentinel-2 red, green and blue, 256 × 256 |
| Loss | Cross-entropy plus Dice on valid pixels |
| Optimizer | AdamW, 0.001 for LoRA and 0.0005 for the decoder |
| Schedule | 8 epochs, batch size 4, 176 steps, seed 42 |
| Training data | 85 images, India and Pakistan |
| Validation data | 65 images, Paraguay (chose epoch 7, water IoU 28.43%) |
| Test data | 67 images, one US flood, opened once |

Water IoU is the overlap between predicted and true water. Higher is better.

| Method on the US test flood | Water IoU | Edge F1 |
| --- | ---: | ---: |
| MNDWI, a fixed formula using green and infrared light | **76.54%** | **83.62%** |
| NDWI, a fixed formula | 52.94% | 63.61% |
| Decoder only, without LoRA | 18.46% | 7.98% |
| **SegFormer-B0 with LoRA** | **17.14%** | **10.23%** |
| Published SegFormer-B0, no training | 7.21% | 0.97% |

LoRA found sharper edges than the decoder alone but marked more dry land as water. MNDWI uses infrared light, which this model never saw. A fair next test gives the model infrared bands and new, unseen floods. One test flood is too little to judge other regions.

Sources: [study design](ADR-019-SEGFORMER-OPTICAL-TRAINING.md), [LoRA code](../src/hydroshield/pipelines/segformer_lora.py), [training code](../src/hydroshield/cli/train_sen1.py) and the local result file `outputs/Training/README.md`.

## 2. Model serialization

| Format | Purpose | Size |
| --- | --- | ---: |
| `adapter.safetensors` | LoRA weights plus the new decoder | 1.7 MB |
| `lora.safetensors` | Full merged model | 14.9 MB |
| ONNX | Format the API serves, without PyTorch | 16.4 MB for the published reference model |

- Safetensors holds only numbers. Loading it cannot run hidden code, unlike a Python pickle file.
- Reloading the adapter gave exactly the same validation output. Merging changed the raw scores by at most 0.0000055.
- The satellite LoRA model is exported to a 15 MB ONNX file. Across the 67 test images, the export changed 2 pixels and kept the 17.14% water IoU.
- A camera release needs an ONNX file with input `[1, 3, 512, 512]` and two outputs: `logits` `[1, 2, 128, 128]` and `embedding` `[1, 256]`.
- Every file is recorded with its SHA-256 hash.

## 3. Model serving

FastAPI loads the ONNX file with ONNX Runtime on the CPU. The service runs on the user's own machine, so camera images and utility records stay local. ONNX keeps PyTorch out of the server.

At startup the API checks the release signature, each file's hash and a test prediction. If any check fails, the model stays off and `/v1/vision/readiness` says why.

The published 512 × 512 SegFormer-B0 reference took 70.6 ms at the median and 93.4 ms at the 95th percentile on a Mac with four CPU threads. It used 484 MB of memory, above the proposed 450 MB target. These figures show speed only. They say nothing about flood accuracy.

Docker runs the same two services:

```sh
docker compose -f backend/compose.yaml -f backend/compose.agents.yaml up --build
```

Open `http://127.0.0.1:8790`. Docker starts without a model release, so the flood model reports `NOT_READY`. The agents still work.

### The trained satellite model, through Flask

```mermaid
flowchart LR
    accTitle: From training to the dashboard
    accDescr: The trained weights in HydroShield-data are exported to ONNX and published to Hugging Face. The Flask satellite agent checks the file and runs it. Its water map goes to the review agents and a person decides.
    D["HydroShield-data<br/>LoRA weights"] --> O["ONNX export<br/>checked on 67 images"]
    O --> H["Hugging Face, approved access only<br/>exact version"]
    O --> F["Flask satellite agent<br/>SHA-256 check"]
    H -.-> F
    F -->|A2A evidence| A["Triage and challenger agents"]
    A --> P["Person decides"]
```

In words: training output becomes one ONNX file. The satellite agent loads it from Hugging Face at an exact version, or from the local folder, and refuses a file whose hash differs. It compares the model's water map with the MNDWI index. The result goes to the review agents as facts. The scene stays on hold whatever the AI answers.

On the dashboard, open **Technical settings**, then **Agentic actions**, choose SAT-01 or SAT-02 and select **Run agents**. SAT-01 is the model's best match among test images with enough water. SAT-02 has its most false water. The expert label is shown to the viewer but never sent to the AI.

To publish the model, sign in once with `.venv/bin/hf auth login`, then run `.venv/bin/python scripts/publish_model.py --upload`. The repository is private by default. With `--public`, anyone can read the page, but the owner approves each download. The script then pins the uploaded version in `configs/satellite_model.pin.json`. Git ignores that file because it names a personal account. NVIDIA's license limits the model to noncommercial use. [Decision record](ADR-020-RESEARCH-MODEL-REGISTRY.md)

### Satellite images from Google Earth Engine

This is optional and off by default. When it is on, SAT-01 and SAT-02 are fetched from Earth Engine on the same pixel grid as the saved copies. The model, the water index and the hold stay the same.

1. Register a Google Cloud project on the [Earth Engine registration page](https://console.cloud.google.com/earth-engine). Choose noncommercial use only if your work qualifies under Google's questions. Commercial work needs a paid plan. The free Community tier has 150 compute hours a month and needs no billing account.
2. Install the client: `uv pip install --python .venv/bin/python 'earthengine-api>=1.7.57,<2'`.
3. Run `bash scripts/earth_engine.sh`. It asks for the project ID, opens Google's sign-in in your browser and tests both scenes. It requests read-only Earth Engine access, not Google Drive.
4. Restart the demo. `bash scripts/earth_engine.sh --off` goes back to the saved images.

| Choice | Reason |
| --- | --- |
| Level-1C (`COPERNICUS/S2_HARMONIZED`) feeds the model | The model was trained on Level-1C. Surface reflectance has different values, so the check script reports it only for comparison |
| Cloud Score+ at 0.6 removes cloudy pixels from the figures | Images with less than half of their area clear are refused |
| Each result records the collection, image IDs, times, tile cloud, clear share and pixel hash | The image can be traced and fetched again |
| Images are kept in `tmp/agents/earth-engine` | Repeated views spend no quota. A failed request waits five minutes before the next try |
| If Earth Engine fails, the saved copy is shown with the reason | A saved image is never labelled as live |

The project ID stays in `configs/earth_engine.pin.json`, which Git ignores. Google's client keeps the sign-in outside the project folder. The Vercel site does not use Earth Engine.

### Hydro, the chat assistant

The **Hydro** bubble on the dashboard answers only from the [water scenarios](SCENARIOS.md): the demo policies, the water-quality readings and the cases. They are stored in Qdrant, and each answer shows the scenario it came from. Questions about the model, the deployment or anything else get "That isn't in HydroShield's scenarios." The water data is synthetic, and these are not approved utility procedures. Model facts are in [model results](MODEL_RESULTS.md).

- `GET /agents/api/hydro/status` shows the index version, the document count and the scenario list.
- `POST /agents/api/hydro/search` with `{"q": "..."}` returns up to five passages.
- `POST /agents/api/hydro/chat` with `{"message": "..."}` returns an answer.

Paste the key in the chat panel or in Technical settings. Both use the same key. With a key, the AI writes an answer from those passages. The service discards an answer that cites no scenario, uses a number or case name the cited scenarios don't contain, or calls water safe or unsafe. It can't catch every wrong sentence, so check the linked scenario. Without a key, Hydro shows the closest passage. Questions about drinking-water safety, treatment or equipment control always get a fixed reply that refers the person to the utility.

The search uses keyword (BM25) vectors, so it needs no embedding model. It can miss a question that uses different words from the documents. After changing the scenarios, run `python3 scripts/build_hydro_index.py`.

### Alerts and the Hugging Face webhook

`GET /agents/api/alerts` lists what needs attention: cases waiting for a person, held cases, unavailable services and new model versions. It is read-only. **Service notices** on Overview shows the unavailable services. Everything that needs a person is a card under the bell.

`POST /agents/api/hooks/huggingface` receives a Hugging Face webhook. It checks the `X-Webhook-Secret` header against the `HF_WEBHOOK_SECRET` server setting and is off when that setting is missing. A push to the pinned repository raises an alert. It never changes the version the product loads. On Vercel the alert lasts only as long as the server instance.

### Records, memory and packages

**Record log.** Receipts, handoffs, cards and alerts go into one append-only table. Each row stores the hash of the row before it. The database refuses edits and deletions, and `GET /agents/api/exports/verify` recomputes the chain. The chain finds a changed, moved or missing row. It cannot see rows cut from the end unless you pass a row count and hash that you saved earlier. Someone with full database access could also rebuild the whole chain, so keep saved hashes somewhere else.

- **SQLite** is the default, in `tmp/agents/agents.sqlite3`. Receipts from the older `decisions.jsonl` are copied in once, and that file stays as it is.
- **Postgres** is used when `DATABASE_URL` is set. `backend/compose.postgres.yaml` starts a local one. A remote database must use encryption. If the database does not answer, a decision is refused and nothing is written elsewhere.
- **Vercel** has no permanent disk, and it runs several copies of the service. Without a shared database, each copy keeps its own temporary records. A decision can then fail, because another copy made the review.
- **Redis** is used on a hosted site when `REDIS_URL` is set and `DATABASE_URL` is not. Each visitor's log, tables and saved steps are one small packed file in Redis, about 30 KB, signed with the visitor's own cookie and kept for six hours. Every copy then sees the same records. This is shared short-lived state, not an audit record: the free plan keeps nothing through a restart.

**Redis Cloud free plan.** It allows 30 MB, 30 connections and 100 operations a second, so the service sets its own [limits](WALKTHROUGH.md#where-records-are-kept). Use an address that starts with `rediss://`, which is encrypted. With a plain `redis://` address the password and the records travel unencrypted, so the service refuses it unless `HYDROSHIELD_ALLOW_PLAIN_REDIS=1` is set. `/agents/ready` says which applies and never shows the address. To check an address from your own computer, put it in `.env` as `REDIS_URL` and run `.venv/bin/python -m backend.agents.shared`.

**Neon on Vercel.** Follow these steps to keep the public site's records for good:

1. Open the project on Vercel, choose **Storage**, and create a **Neon** Postgres database. Nothing else is needed from Neon, so turn off its Auth option.
2. Add `psycopg[binary]>=3.2,<4` to `deploy/vercel/pyproject.toml`, then connect it to the `hydroshield-demo` project for **Production** and **Preview**. Leave the custom prefix empty. Vercel then sets `DATABASE_URL`, which shares connections, and `DATABASE_URL_UNPOOLED`, which is direct.
3. Deploy again. Vercel applies new settings only to new deployments.
4. The service creates its tables at its first start. To do it earlier, run `python -m backend.agents.tables` with both settings in your own terminal. It uses the direct address.
5. Open `/agents/ready`. `record_store` must say Postgres. It never shows the address.

Records on a permanent database stay there, also the name that a visitor types with a decision. The database refuses to delete them, so ask visitors for an alias.
- **Downloads** are turned off on a hosted site, because receipts hold typed names. Setting `HYDROSHIELD_EXPORT_TOKEN` turns them on for callers who send it as a bearer token.

**Saved steps.** LangGraph saves each finished step in two more tables of the same database, so a stopped run can continue. They are deleted after seven days. Unlike the record log they can change, and they never hold a key. The question you typed is not saved either.

**Caches.** Each one has a limit on items, bytes and age.

| Cache | Limit |
| --- | --- |
| Satellite results | 8 results, 16 MB, 1 hour |
| Earth Engine images in memory | 4 images, 32 MB, 1 hour |
| Earth Engine images on disk | 8 files, 30 days |
| Hydro searches | 128 searches, 2 MB, 1 hour |
| AI answers | 128 answers, 1 MB, 10 minutes, for the same key and question. Removed with the key |

The model loads once per process. A key is dropped when you remove it or after an hour without use.

**Why Qdrant and not pgvector.** See [ADR-022](ADR-022-AGENT-RECORDS-AND-SEARCH-STORE.md).

**Memory.** Python frees unused objects itself, so the code never calls `gc.collect()`, turns collection off or changes its limits. Memory stays bounded because every cache does. `scripts/measure_agent_memory.py` runs every case in one process. It fell from about 213 MB to about 148 MB, because ONNX Runtime now returns its working memory. Under the real server on a Mac there was no measurable change: about 230 MB before and after. Preloading the app in Gunicorn with `gc.freeze()` used about 30 MB more, because there is only one worker to share with, so it is not used.

### Calls from other sites (CORS)

The service accepts calls only from its own site unless `HYDROSHIELD_CORS_ORIGINS` lists exact addresses, separated by commas. The public demo allows `http://127.0.0.1:8765` and `http://localhost:8765`, so the local dashboard can call it. Cookies are never accepted from another site, and human decisions stay same-site. `deploy/vercel/vercel.json` sets the same rule for `/api/health`.

### Public demo on Vercel

A synthetic copy runs at [hydroshield-demo.vercel.app](https://hydroshield-demo.vercel.app). Anyone with the link can open it. It has no utility data and no API key. Visitors add their own OpenRouter, Gemini or Groq key.

| | On your computer | On Vercel |
| --- | --- | --- |
| Where the key is kept | Agent service memory, up to one idle hour | The visitor's browser tab, sent with each request |
| Camera flood model | Synthetic test release | Status read from the model service on Railway, also a synthetic test release |
| Trained satellite model | Runs on SAT-01 and SAT-02 | Same. The file stays on the server and no address returns it |
| Decisions | Saved in `tmp/` | Temporary, lost when Vercel restarts the service |

`bash scripts/build_vercel.sh` collects the files into `tmp/vercel-demo`. It checks the satellite model and scenes against their SHA-256 values, and stops if it finds a key or a personal path. It does not deploy.

LangGraph adds about 44 MB of packages, and 24 MB of that is one library (`zstandard`) used only to upload traces to LangSmith. HydroShield never does that, so `deploy/vercel/pyproject.toml` leaves it out. That leaves about 20 MB. With the extra library, Vercel passes its size limit and downloads most packages again each time a function starts. Without it, every package fits in the bundle, at about 230 MB for each function. There is little room left, so measure again before adding a package: run `npx vercel build --prod` on a copy of `tmp/vercel-demo` and look for `exceeds the standard size`. The evals and the MCP server are not copied to Vercel.


### Camera model service on Railway

[hydroshield-production.up.railway.app/health](https://hydroshield-production.up.railway.app/health) runs the FastAPI model service from `backend/Dockerfile`. It has no agents, no Hydro chat and no OpenRouter key. The public demo forwards 12 paths to it under `/edge`, and none of them add evidence or approve reviews. [Setup](DEPLOY_VERCEL_RAILWAY.md). The vision agent reads the readiness path through `HYDROSHIELD_VISION_STATUS_URL`. If Railway does not answer within 5 seconds, the status is `UNREACHABLE` and the cases work as before.

Without `HYDROSHIELD_API_TOKEN`, anyone can use Railway's read and evaluation routes. Routes that add evidence or approve reviews stay closed. Set the token in Railway to close the rest. The readiness path stays open.

Before deploying to Vercel, delete any `.env.local` that Vercel's `link` command creates, because it holds an access token. The configuration also excludes it.

## 4. API integration

Every route, with its live status, is in the [endpoint map](ENDPOINTS.md).

| Endpoint | Purpose |
| --- | --- |
| `GET /v1/vision/readiness` | Is a checked model available, and what kind? |
| `POST /v1/vision/analyze` | Segment one registered image |
| `POST /a2a/v1/message:send` | Let another agent read model status or evidence |
| `POST /api/review` (port 8790) | Run the review agents on one case |
| `GET /api/alerts` (port 8790) | List open alerts |
| `POST /api/hooks/huggingface` (port 8790) | Receive a signed Hugging Face webhook |
| `POST /api/satellite` (port 8790) | Run the trained satellite model on an example scene |
| `POST /api/decision` (port 8790) | Record a person's decision |
| `POST /api/key` (port 8790) | Check the user's OpenRouter, Gemini or Groq key and keep it for the session |
| `POST /api/live-test`, `POST /api/review-focus` (port 8790) | Test the model route and the public-study pipeline with fixed inputs |

In the local demo, put `/edge` before the first three paths. The dashboard also offers the port 8790 paths under `/agents`, for example `/agents/api/review` on port 8765.

Request to `/edge/v1/vision/analyze`:

```json
{"frame_path": "synthetic_frame.png", "basin_id": "basin-1", "jurisdiction": "utility-1",
 "case_time_utc": "2024-12-31T00:00:00Z", "reference_line_y_px": 90, "meters_per_pixel": 0.01}
```

Part of the response from the synthetic test model:

```json
{"status": "NEEDS_HUMAN_REVIEW",
 "vision": {"water_fraction": 0.46875, "waterline_y_px": 68.0,
            "water_level_delta_m": 0.22, "water_level_delta_basis": "synthetic_fixture"}}
```

Request to `/api/review`:

```json
{"case_id": "INTAKE-02", "question": "Why is this case on hold?"}
```

The response gives the suggested step, the facts cited, any hold, the model used and `human_decision: "AWAITING"`.

## 5. Security considerations

- **API key.** The user pastes their own OpenRouter, Gemini or Groq key (BYOK) under **Technical settings** on the dashboard. The dashboard forwards it once to the agent service and does not keep it. The agent service keeps it in memory for that browser session. It is never saved, logged or sent back to the browser. It stops working after an hour without use. On Vercel the key stays in the browser tab, passes through the server with each request and is not stored. On your own computer you can put a key in `.env` instead. See [AI keys in a `.env` file](../README.md#ai-keys-in-a-env-file).
- **What leaves the machine.** Only the synthetic case facts, the user's question and, for the image check, one public satellite image go to the provider that issued the key, over HTTPS. Gemini requests ask Google not to store them, but with a free key Google may still use them to improve its products. Groq says it does not keep requests by default, but it may log them for up to 30 days to fix errors or check misuse, unless you turn on Zero Data Retention in your account. OpenRouter requests ask for providers with zero data retention and no data collection. Do not send real utility records without a separate review.
- **Prompt injection.** A question can contain hostile instructions. The model has only read tools, can only suggest listed options, and every answer is checked again locally. Displayed explanations are fixed text, not model text.
- **Access.** Both services answer on localhost. Cross-site requests are blocked, and session cookies are `HttpOnly` and `SameSite=Strict`. The FastAPI service supports hashed bearer tokens with roles. The Flask service has no user accounts.
- **Roles and tenants.** The server checks the visitor's role on every action ([table](ENDPOINTS.md#roles-and-tenants)). Visitors pick their own role, so this shows who does what and is not a security control. Set `HYDROSHIELD_TENANT` to keep one organization's records, cards, runs and search passages apart from another's in a shared database. Each running copy serves one tenant.
- **Containers.** They run as a non-root user with a read-only filesystem and no extra privileges. Python packages are pinned by hash.
- **Spending.** Each browser session can run 30 AI requests an hour, and the whole site 600. Decisions are limited to 20 a minute for each session and 200 for the site. Copies of a hosted service count together in Redis.

Before any use beyond one machine, add user accounts, HTTPS at the server and a security review.

## 6. Monitoring and logging

| What | Where |
| --- | --- |
| AI calls, failures, rejected answers, fallbacks, tokens, cost, median and 95th percentile response time | `GET /api/metrics` on port 8790, reset at restart |
| One JSON line per step, AI call, change or refusal | `logs/demo-agents.log` and `logs/demo-server.log` |
| The last 300 events of each service, with filters | **System overview**, for the supervisor and energy and control |
| Every decision, handoff, card and alert | `tmp/agents/agents.sqlite3`, or Postgres |
| Model release state and blockers | `GET /v1/vision/readiness` |
| Accuracy limits for an approved camera site | `GET /v1/vision/target-metrics` |

Docker checks the health of both services every 30 seconds. **There is no automatic alerting yet.** Useful first alerts are a model that becomes `NOT_READY`, a rise in rejected AI answers, and slow responses. Tracking a live model's accuracy also needs real, labeled images from the site.

## What has been tested

- Automated tests cover the agent rules, key handling and failure cases: `tests/test_agents.py`.
- The browser flow, both containers and the A2A link were run on the Mac with synthetic cases.
- `scripts/walkthrough_test.py` follows the [product walkthrough](WALKTHROUGH.md) on a private copy. `pytest -m walkthrough` runs the same steps. The repository has no CI service yet, so run the tests before each push.
- The saved steps, record log and tables were also tested on Postgres 18. Three copies of the hosted service shared it: 12 visitors at a time made 24 reviews on one copy and decided on another, and no record or decision was lost. Neon itself has not been tested yet.
- AI answers were simulated in the tests. On 16 December 2026 OpenRouter accepted a real key but had no credit, and Gemini accepted a real key but its model was overloaded (HTTP 503). Later that day Gemini answered both agents for INTAKE-01, in about 3.3 seconds and 1,100 tokens each. That was before the LangGraph flow.
- **Still to do:** test the LangGraph flow with a real key, under Technical settings on the dashboard, or with `bash scripts/test_openrouter.sh`.
