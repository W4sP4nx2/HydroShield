# HydroShield MVP architecture

**14 December 2026 · Research and synthetic demonstration**

HydroShield helps a reviewer decide whether a raw-water reading warrants investigation. The current demo explains two fixed intake cases. The public research dashboard measures environmental context. A utility pilot still needs permission, aligned observations and a comparison with the operator's existing process.

[Working demo and setup](../README.md) · [API contracts](ARCHITECTURE.md) · [Phase review](PROJECT_PHASE_REVIEW.md) · [Detailed diagrams](../DIAGRAMS.md) · [Evidence sources](../cites/README.md)

## What runs today

The demo uses one route for the queue and review. A separate local replay exercises policy retrieval. A third path evaluates models offline.

```mermaid
flowchart TB
    accTitle: Three independent paths through the HydroShield prototype
    accDescr: The synthetic demo shows locked decisions to a reviewer. Local sensor rules and scoped procedures support a separate review. Offline optical and camera tests produce research scores only.
    subgraph Demo["Synthetic intake demo"]
        direction TB
        K["Two fixed cases"] --> A["POST /api/demo"]
        A --> D["Rule outcome and evidence"]
        A -. Optional .-> O["OpenRouter chooses a review focus"]
        O -. Valid choice only .-> D
        D --> H["Human reviewer"]
    end
    subgraph Local["Local evidence replay"]
        direction TB
        S["Time and quality checks"] --> R["Sensor rule"]
        R -->|Flagged| Q["Scoped Qdrant search"]
        Q --> G["Check cited procedure"]
        G -. Optional .-> L["Ollama wording"]
        G --> V["Review evidence locally"]
        L -. Validate wording .-> V
        R -->|Missing reading| F["Hold for a feed check"]
    end
    subgraph Study["Offline vision research"]
        direction TB
        B["Sentinel-2 with labels"] --> M["Compare MNDWI and RGB models"]
        C["Labeled camera frames"] --> T["Frozen SegFormer-B0"]
        M --> E["Research reports"]
        T --> E
    end
```

### How to read the diagram

1. **Synthetic intake.** `INTAKE-01` has readings of 34 and 38 NTU five minutes apart, both above the example 30 NTU threshold. `INTAKE-02` has 36 NTU and then a missing scheduled reading. The first qualifies for review. The second stays on hold. These are invented test values. A hosting secret and sign-in enable an optional evidence choice. Neither the external provider nor the model decides whether the case qualifies.
2. **Local evidence.** The local replay checks the station, timestamps, units and quality. It filters policies by approved scope and effective date before similarity search. The reviewer can use the cited text directly. Invalid wording or a timeout leaves the evidence for review. Missing observations follow a feed check. Normal cases need no generation. The replay combines unrelated public samples on a simulated clock to exercise the software.
3. **Offline research.** Satellite and camera results have different reference labels, methods and denominators. No arrow connects these scores to a case decision. Joining evidence in a field study would require a matched site, observation window and approved release.

## Current evidence and next action

| Track | Evidence available | Next decision |
| --- | --- | --- |
| [Intake demo](../frontend/site/worker.js) | One API shows the two fixed outcomes and the next reviewer. | Check whether a named operator can explain each decision, identify missing evidence and choose a handoff. |
| [Local retrieval](LOCAL_REPLAY.md) | The replay isolated three eligible procedures from five synthetic records. A local formatter returned a cited extract. | Measure citation accuracy, abstention and recovery on an approved corpus. |
| [Optical segmentation](SATELLITE_EVALUATION.md) | On 67 US test chips, MNDWI scored 76.54% water IoU. The trained SegFormer-B0 LoRA candidate scored 17.14%. | Keep serving disabled. Reserve new events before testing infrared inputs. |
| [Camera baseline](BASELINE.md) | Frozen ADE20K weights yielded 30.27% water IoU and 40.95% recall over 2,096 Lake St. Moritz frames. | Resolve 22 duplicate groups covering 63 MaSTr1325 images before supervised camera training. |
| [Brazil context](../configs/public_satellite_context.json) | Sentinel imagery and native-grid rainfall observations provide dated context for Blumenau. | Review event labels, spatial alignment and coverage independently. |
| [Utility outcomes](DATA_REQUEST_AND_PILOT_PROTOCOL.md) | Synthetic workflows can exercise coverage and workload calculations. | Obtain written scope, a baseline and independently reviewed outcomes before measuring operator benefit. |

The historical partial camera checkpoint stays on hold. Its legacy label handling and split provenance cannot support release. The [optical run](ADR-019-SEGFORMER-OPTICAL-TRAINING.md) has a separate split and cannot satisfy a camera release gate.

## 1. Source and product paths

- **Public satellite.** Collect Sentinel and IMERG, validate source manifests and
  hashes, apply scene, cloud and nodata rules, and record output coverage at the
  supported temporal and spatial resolutions. An executive sees the dated
  observations, missing layers and claim limits and decides whether to stop,
  continue research, fund validation or seek independent review.
- **Camera model.** Use the MaSTr1325 marine success criterion for learnability.
  Keep satellite imagery and UAV FloodNet as separate evaluation domains.
- **Future utility evidence.** Keep historian, lab, maintenance, defensive OT
  and policy in distinct contracts. A utility water-quality incident requires a
  valid in-window detector trigger or qualified abnormal lab result under an
  approved decision basis. Satellite and camera layers supply context. Lab
  confirmation and operator authority remain with qualified people. Public
  warnings and plant commands are outside this MVP.

## 2. Supervised vision lifecycle

| Gate | Evidence and owner | Pipeline effect |
| --- | --- | --- |
| Input review | Data steward verifies rights, labels and provenance. An accountable human finalizes all duplicate groups and refreezes the portable manifest, EDA and data archive. Strict Pydantic receipts bind the hashes. | Missing or mismatched evidence stops gradients. The notebook, fixed lifecycle graph and direct MaSTr1325 trainer all verify the refreeze. |
| Run authorization | Verify exact project/data/authorization hashes against the external registry. Use the approved checkpoint revision and noncommercial thesis scope. | Colab GPU is the active path. Kaggle CUDA is an alternate runner under the same evidence gates. |
| Learnability | Shared 512 × 512 RGB letterbox, nearest-neighbour masks and map `0/2 → 0`, `1 → 1`, `4/255 → 255`. Run shape smoke and ten distinct train groups with finite nonzero gradients and water IoU ≥0.95. | The same-manifest overfit pass opens warm training. |
| Train and score | CE + soft Dice with AdamW. Select on calibration Boundary F1 at 3 px, verify ONNX parity on calibration and freeze checkpoint, export, preprocessing and thresholds before the locked test. | Report Water IoU, Dice/F1, precision, recall, Boundary F1, waterline error and slice denominators. With no verified capture groups or genuine dry scenes, results support exploratory diagnostics. |
| Runtime and release | Compare PyTorch and ONNX Runtime logits, embeddings and postprocessed masks. Measure cold/warm p50/p95, peak RSS, artifact bytes and failures on the named hardware. | Return an unpromoted research candidate. An accountable release owner makes a separate decision against an exact dossier. |

Use the documented [human duplicate-review workflow](MASTR1325_DUPLICATE_REVIEW_GATE.md)
and [Colab runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md). The older proposed
metric, latency, memory and size goals are targets. A satellite model needs
co-temporal georeferenced data and its own event-disjoint evaluation.

## 3. Agent team and orchestration

The [offline data replay](SYNTHETIC_DATA_REPLAY.md) accepts only a normalized
synthetic IoT schedule and readings. It enforces a typed input boundary and
derives counts, leakage, and diagnostic drift before reviewers see aggregate
receipts. The two engines must agree. The resulting `FIXTURE_PASS` or `HOLD`
cannot enable a training stage.


Direct typed Python owns source-control, data, equation, leakage, model-risk
and capability checks. The optional fixed LangGraph fans out those same
functions. It joins strict Pydantic receipts keyed to the evidence manifest and
candidate revision, rejects missing or divergent checks, and pauses for exact
human approval. The pre-training review graph generates receipts. The separate
optional vision lifecycle graph invokes the deterministic CLI stages after
a matching human approval and stops on training or export failure.

- **Gemini native structured API** is a no-tools critic over aggregate receipts.
  `HOLD` or `ESCALATE` can add a review interrupt. `NO_NEW_BLOCKER`
  preserves the existing result. Gemini Decisions is an opt-in shadow
  experiment on adjudicated cases. Confidence stays outside the authority gate.
- **OpenRouter** can select a permitted evidence item in the hosted demo via Decisions. The [TypeScript terminal](../frontend/terminal/README.md) calls the same handler in memory and has its own explicit `--advise` mode. A separate experiment tests fixed synthetic summaries through Chat Completions.
  A future approved formatting trial may compare pinned routes on public
  summaries and translations. Local schema and citation checks govern display.
- **Evaluation** measures blocker precision/recall, unsupported citations,
  human overrides, latency, cost and forbidden tool attempts. The seven
  current fixture cases establish reducer equivalence. Model quality and
  reviewer value require their respective evals.

See [ADR-013](ADR-013-ADVISORY-PROVIDERS-AND-TRAINING-GATES.md) for provider and
technology choices. Use [the diagrams](../DIAGRAMS.md) for sequence and branches.

## 4. Deployment-readiness boundary

The architecture is designed to make later deployment evidence possible; it is
not presently enterprise-ready. Promotion requires:

1. deterministic preprocessing and revision-bound outputs;
2. hashes for source, model, calibration, code and policy artifacts;
3. grouped, independent evaluation and hard-negative evidence;
4. human authority over every operational decision;
5. fail-closed behavior for invalid, missing or cross-scope evidence;
6. deny-by-default identity, durable audit and cross-utility isolation; and
7. measured capacity, latency, memory, recovery and manual fallback for the
   named deployment profile.

## 5. Retrieval and formatting boundary

An effective approved policy must match jurisdiction and basin before retrieval.
Before local Qdrant ranking, match approved jurisdiction, basin and effective
dates. Return revision-bound citations and the deterministic evidence view.
Optional formatting runs after that gate. Cache only a validated summary or
translation keyed by source and receipt digests, task, target language, scope,
policy/index versions, model/provider and prompt/schema versions. Scope and
citations are rechecked on a hit. The OpenRouter smoke has a 24-hour fixture cache.
The offline Qdrant presentation helper also exercises bounded summary and
translation caching with injected formatters. A provider replay needs an
approved corpus and fidelity eval. Utility and laboratory interpretation remain human
decisions. [Offline presentation and cache](NATIVE_RAG_INTEGRATION.md#offline-presentation-and-cache) ·
[ISO evidence themes](DATA_MODEL_SERVICE_READINESS.md#iso-evidence-themes).

## 6. Outcome boundary

The two headline pilot measures are median anomaly-onset-to-acknowledgement
minutes, with p90 and coverage, and false review cases per explicit eligible
station-day, with total reviews and missed events. The
optional vision module uses Waterline Boundary F1 within three pixels as a
technical release gate. It does not replace the pilot outcomes.

## 7. Compute boundary

The [satellite study](SATELLITE_EVALUATION.md) ran locally. Its weights remain outside the service. The camera protocol reserves heavy supervised work for a separately authorized GPU environment. Only approved inference, validation, embedded retrieval and optional local formatting belong on the edge. Measure the entire workload on the target device before claiming it fits.

## 8. People, resources and learning boundary

We design the workflow around the operator's existing alarm, procedure,
staffing, connectivity and acknowledgement practices rather than assuming a new
interface is useful. The operator retains decision authority. Data stewards,
water-quality managers and IT/OT security owners control permission, meaning,
retention and access; an independent researcher reviews the study design and
interpretation. These roles are needed but no partnership is confirmed.

Public data and fixtures rehearse reproducibility only. After the public-
readiness gate, an authorized one-site study must establish whether fragmented
evidence creates a material delay and whether a traceable case changes outcomes
without unsafe workload. Each gate records observations, interpretations and a
continue, narrow, pivot or stop decision. Manual procedures remain available
when the service, context source or model is unavailable.

The public-data rehearsal has its own explicit study class and never enters the
operator case path. Mendeley distribution-system telemetry rehearses source
contracts, maintenance-window handling and chronological/location grouping.
A separately pinned ANA station export will rehearse station/basin grouping,
seasonal missingness and shift. Both feed aggregate receipts only. Conformal
abstention remains blocked until an endpoint and calibration split are frozen;
operator acknowledgement time and false reviews per eligible station-day remain
reserved for `FUTURE_UTILITY_STUDY`. See
[`PUBLIC_BENCHMARK_REHEARSAL.md`](PUBLIC_BENCHMARK_REHEARSAL.md).

## 9. Ecosystem and funding boundary

Climate-finance and philanthropy evidence explains the wider adaptation
environment. It is not part of the runtime, a current business model or proof
of customer demand. Patient support may later fund independent validation,
accessibility or participation, but it cannot replace technical receipts,
authorized target evidence or operator observation.

See the [canonical PRD](PRODUCT_REQUIREMENTS.md), [accessible diagrams](../DIAGRAMS.md),
[agent-team feasibility decision](AGENT_TEAM_FEASIBILITY_ALIGNMENT.md),
[compute ADR](ADR-001-COMPUTE-AND-NOTEBOOKS.md), and [data request](DATA_REQUEST_AND_PILOT_PROTOCOL.md).
