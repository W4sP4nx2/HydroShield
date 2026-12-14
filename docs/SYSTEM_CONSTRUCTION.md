# Building the optional HydroShield vision path to an operator decision

> Scope note (2026-11-27): camera construction below applies to the optional
> vision subsystem. The current water-quality case can be triggered by valid IoT,
> SCADA, or laboratory evidence without a camera; the canonical contract is in
> `docs/PRODUCT_REQUIREMENTS.md`.

A utility operator sees the camera waterline rise while the gauge stays flat. Does the camera show glare, has a sensor gone stale, or is there an event to investigate? HydroShield should present the two observations, their quality and timing, and the applicable local procedure. The operator owns the investigation and any physical intervention. The first deliverable is smaller: a reproducible water mask on a camera the model has never seen. See the [implementation checklist](../implementation.md), [system diagrams](../DIAGRAMS.md), [foundation audit](foundation_audit.md), [dataset ledger](DATASETS.md), [shared preprocessing proof](PREPROCESSING.md), and [Colab GPU runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md).

## Build on the existing boundaries

| Boundary | Responsibility | First evidence |
| --- | --- | --- |
| Model development, `src/hydroshield/` and `configs/` | Keep the frozen patch classifier as a baseline. The paired-mask contract, Colab CUDA training hooks, evaluation metrics and fixed two-output exporter now live here. Heavy experiments run on free accelerator capacity using permitted data. | The code foundation has unit evidence. A real grouped manifest, GPU gradient report, held-out predictions and metrics for one student remain missing. |
| Model files, `artifacts/models/` and `artifacts/reports/` | Keep versioned weights separate from code. Bundle model digest, preprocessing, class map, embedding width, training manifest revision, calibration and evaluation reports. Configure the selected file via `HYDROSHIELD_MODEL_PATH`. | Load the approved revision explicitly. The current default is `artifacts/segformer_b0.onnx`. |
| Backend, `backend/app/` | Today FastAPI exposes health, analysis and scoped evidence ingestion. ONNX and OpenCV produce image measurements. Embedded Qdrant retrieves precedents and SOPs. Local Ollama formats cards after checks. | Existing API and gate tests cover behavior with fixtures. Artifact-backed accuracy and runtime measurements remain open. |
| Frontend, `frontend/` | The [local dashboard](../README.md#start-with-the-local-demo), [worker](../frontend/site/worker.js) and [terminal](../frontend/terminal/README.md) present review evidence. The worker and terminal share the same demo handler. |
| Optional review worker | Run the model-free ADK graph in the separate replay environment. The native Gemini critic has a separate dependency set and uses approved aggregates. | Compare the frozen cases with direct Python and LangGraph. Measure provider value on independently labelled cases in a separate trial. |

## From sensors to a case

1. **Observe.** Each frame analysis yields a basin, jurisdiction, site, timestamp, model revision, mask and uncertainty. The proposed telemetry adapter reads an authorized historian export of physical IoT measurements and supervisory control and data acquisition (SCADA) events, recording station, UTC time, units, source and quality. Pilot with recorded data.
2. **Detect.** The vision model estimates visible water. A separate telemetry detector flags unusual sequences or state inconsistencies against that site's normal operation. Start with a fixed rule evaluated on chronological replay. Preserve the event label and source. A deviation calls for investigation and leaves cause undetermined.
3. **Correlate.** Join streams by an approved camera–station mapping and an explicit time window derived from sampling cadence and clock error. A match records both timestamps and the offset. Stale, missing, conflicting or uncalibrated measurements create a review case. Never join independent basins solely because timestamps match.
4. **Explain.** Attach the approved model dossier and the effective local SOP. The dossier says which dataset revision, label definition, sites and failure cases were evaluated. A retrieved training summary explains the limits of a prediction. Historical incident matches supply context. Neither supplies the operator's policy.
5. **Escalate.** The duty operator owns the case. A named release owner authorizes publication of models and reports. A high-risk operational response follows the utility's independent approval procedure outside the agent tools. The proposed interface to operational networks is read-only.

## Review orchestration and MCP building blocks

Use typed Python for the gate and LangGraph for the first orchestration comparison.
The isolated ADK graph replays the same six deterministic checks using in-memory
sessions. Keep immutable reports and the decision ledger outside conversational
memory. A model-backed role may draft a summary from permitted evidence.
[Architecture decision](ADR-013-ADVISORY-PROVIDERS-AND-TRAINING-GATES.md) ·
Framework replay (`outputs/HydroShield-agent-replay.md`)

MCP supplies discovery and typed calls between the worker and a small evidence service. The service verifies the caller on every call and resolves basin and jurisdiction from trusted identity. It intersects those grants with the requested case, filters records before retrieval, and returns approved fields with source IDs, effective dates and revisions. Treat returned text as evidence. An instruction embedded in an SOP, model card or dataset card has no tool authority. [Model Context Protocol specification](https://modelcontextprotocol.io/specification)

| Proposed MCP tool | Allowed role | Result |
| --- | --- | --- |
| `get_case_evidence(case_id)` | Development, Security | Redacted observation and telemetry references with timestamps, units, scope and quality flags. |
| `get_model_dossier(model_digest)` | Development, Security | Approved manifest revision, label map, test slices, calibration revision and known limitations. |
| `get_effective_sop(case_id, as_of)` | Security | Effective, scoped SOP revision, applicability predicates, approved actions and citations. The service binds the requested time to the case or review purpose. |

These names specify the planned allowlist. The current backend exposes HTTP routes and has no MCP server. During pilot acceptance, capture the actual paginated `tools/list` result for each role and compare names and schema digests with the reviewed allowlist. Enforce permissions at the server even for direct calls. A discovery mismatch, unavailable source, invalid revision or denied call produces a review record. The worker cannot publish, change policy or issue a control command.

### Typed Development-to-Security handoff

| Record | Required fields and checks |
| --- | --- |
| `CaseBrief` | Case ID, requested outcome, allowed site scope, assigned operator, evidence window and completion condition. Example outcome: determine whether the disagreement needs gauge inspection. |
| `DevelopmentPacket` | Schema version, case ID, scope, model digest, dataset and calibration revisions, observation IDs, quality flags and proposed finding. Validate field types, forbid extra fields and resolve references server-side. Hash canonical packet bytes. |
| `SecurityReview` | Packet hash, effective policy revision, role-specific tool inventory digest, reviewer identity, decision of accept/reject/escalate, reasons and citation IDs. Re-resolve scope, validity dates, measurement quality and permitted actions. |
| `HumanDecision` | Case and packet hash, review ID, owner, timestamp, disposition and publication status. Only the designated person can authorize release. A changed model, packet, policy or tool inventory requires a new review. |

Use Pydantic strict models with a closed field set. Represent revision digests as validated SHA-256 hex strings, `case_id` as a UUID, timestamps as timezone-aware datetimes, evidence references as a nonempty list of typed IDs, and decisions as a closed enum. Verify the bytes behind each referenced digest before accepting a handoff. Give each role its own identity, scope and session view. Session state and prompt text cannot grant privileges.

For example, a packet with a missing model digest is rejected at schema validation. A well-formed packet for basin A citing a basin B procedure is rejected during authorization. An older decision cannot authorize a packet calculated with a new calibration. The backend records the actor, requested operation, revisions, outcome and reason for each attempt in an append-only ledger. Keep operational raw data outside that ledger. Replays use a case and revision key to avoid duplicate decisions.

| Lens | Decision | Evidence to retain |
| --- | --- | --- |
| Strategy | A single case brief defines the output, two roles and a human owner. | Brief, packet and separately attributed review of the same digest. |
| Policy | Validate artifacts and scope effects before any release. | Rejected malformed and cross-scope examples, discovered tool lists, revision checks and ledger entries. |
| Culture | Duty operator owns escalation. Release owner owns publication. | Assignment, acknowledgement, rationale, final disposition and record of who published which revision. |

### Framework decisions

Direct Python and Pydantic own the typed review contract. LangGraph is the primary orchestration comparison and ADK has an isolated synthetic replay. Pydantic AI is an alternative orchestration framework to reconsider only if a concrete need emerges. Google's Gen AI SDK notebook illustrates provider calls and is optional reference material. The proposed pilot follows a fixed workflow with explicit handoffs, drawing on Anthropic's workflow guidance and ChatDev's division of roles. Their examples do not establish detection accuracy at a utility. [Google Gen AI notebook](https://github.com/GoogleCloudPlatform/generative-ai/blob/main/sdk/intro_genai_sdk.ipynb) · [Pydantic AI](https://github.com/pydantic/pydantic-ai) · [Building effective agents](https://www.anthropic.com/research/building-effective-agents) · [ChatDev](https://aclanthology.org/2024.acl-long.810/)

## Training and privacy choice

Start with ordinary centralized fine-tuning of SegFormer-B0 on permitted public images. Train the head, then compare unfreezing the encoder. Measure errors by site and condition. A private cloud describes where training runs. Full or partial fine-tuning determines which weights change. Restricted records require a utility-approved environment and data-use decision before processing.

Consider federated averaging only if participating sites must keep raw images local and can coordinate repeated rounds. The server typically averages weighted local model updates. Unequal site sizes and differing conditions can favor common sites. Check each site's results. Consider DP-SGD only when a private-data release needs quantified privacy protection. Specify the protected unit, gradient clipping, noise and accounted epsilon and delta, then remeasure rare-event recall and boundary quality. These choices can be combined. The public-data baseline requires neither a federation nor a privacy accountant. [Federated averaging](https://proceedings.mlr.press/v54/mcmahan17a.html) · [Opacus privacy accounting](https://opacus.ai/docs/faq)
