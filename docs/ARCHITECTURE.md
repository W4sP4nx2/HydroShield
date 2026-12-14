# From a reading to human review

[Overview](../README.md) · [Camera baseline](BASELINE.md) · [Detailed diagrams](../DIAGRAMS.md) · [Local replay](LOCAL_REPLAY.md)

An operator needs to know whether an unusual reading is credible and who should check it next. The local workflow checks readings and supporting evidence. The hosted demo illustrates two synthetic outcomes through one route. Its worker cannot access the local data workspace.

```mermaid
flowchart TD
    accTitle: HydroShield local evidence workflow and separate demo
    accDescr: Sensor rules determine a case. Quality-screened satellite and camera evidence can add context when location and time agree. Local Qdrant finds eligible documents and optional Ollama proposes cited wording. Uncertain evidence goes to a reviewer. A separate synthetic demo sends only a choice of review focus to OpenRouter.
    subgraph Local["Local research workflow"]
        direction TB
        S["Sensor CSV and lab results"] --> Q["Check site, time, units and freshness"]
        Q --> R{"Intake rule"}
        R -->|Gap or stale input| H["Hold for a feed check"]
        R -->|Qualifies| C["Review case"]
        R -->|Normal| N["Record normal result"]
        A["Satellite imagery"] --> W["Cloud and coverage checks, NDWI or MNDWI"]
        B["Camera image"] --> V["SegFormer-B0 water mask"]
        W --> J{"Matching site and time?"}
        V --> J
        J -->|Yes| CTX["Attach context only to an existing case"]
        C --> CTX
        CTX --> E
        J -->|No| X["Keep separate research evidence"]
        P["Approved procedures"] --> D["Chunk, embed and index in local Qdrant"]
        C --> E["Find valid procedures for basin, jurisdiction and case time"]
        D --> E
        E --> G{"Eligible evidence and confidence?"}
        G -->|Yes| O["Optional local Ollama wording"]
        G -->|No| U["Show uncertainty and permitted evidence"]
        O --> T{"Citations and wording verified?"}
        T -->|No or timeout| U
        T -->|Yes| Y["Human review and recorded disposition"]
        U --> Y
        H --> Y
    end
    subgraph Demo["Separate synthetic demo"]
        direction TB
        F["Two fixed cases"] --> M["POST /api/demo"]
        M --> Z["Show rule outcome and next reviewer"]
        M -. Optional .-> K["OpenRouter Decisions selects review focus"]
        K -. Allowed choice only .-> Z
    end
```

**Reading the diagram.** The local and hosted paths do not exchange records. In the local path, the trigger is a sensor rule. Camera and satellite observations may accompany a case after checks. The camera branch by itself cannot qualify a turbidity event. The public samples in the existing replay come from different places and dates. They demonstrate the components separately. The proposed matched-site workflow still requires validation.

1. **Check the inputs.** The [case engine](../src/hydroshield/case_engine.py) checks the site and scheduled observations. Missing or stale readings lead to a hold. An image cannot replace a missing measurement.
2. **Evaluate imagery independently.** The [camera model](../src/hydroshield/models/segformer.py) estimates a pixel mask. Satellite methods use aligned bands and cloud masks. Low coverage limits the claim. RGB imagery alone cannot supply a near-infrared band.
3. **Retrieve evidence.** [Qdrant](../backend/app/rag/qdrant_store.py) searches eligible chunks. Enforce the active release, role, basin, jurisdiction, effective dates and policy IDs before using a match. If evidence or calibration is inadequate, the [grounding checks](../backend/app/rag/grounding_gate.py) return the case to a person. [Ollama](../backend/app/rag/ollama_synthesizer.py) can format a supported summary when enabled.
4. **Record responsibility.** A reviewer checks the readings, exclusions and sources. The separate approval and commit steps bind the record to the authorized reviewer. A model response cannot issue an approval.

## Public-facing demo contract

The [worker](../frontend/site/worker.js) serves the page at `/`. Both actions use **one** `POST /api/demo` route with JSON. There is no client-supplied prompt or local file upload.

| Request | Result |
| --- | --- |
| `{"action":"demo"}` | Load both cases and the rule decisions. |
| `{"action":"review","caseId":"INTAKE-01"}` | Two high readings qualify. Inspect the readings or bench context. |
| `{"action":"review","caseId":"INTAKE-02"}` | A missing scheduled reading holds the case. Inspect the gap or bench context. |

A trusted hosting layer supplies the signed-in identity. Only the host may set `OPENROUTER_API_KEY`. The worker sends fixed synthetic fields when both are present, accepts only a permitted focus for that case and displays local wording. A missing key, unavailable provider or invalid choice falls back to the replay. The [worker tests](../frontend/tests/site.test.js) simulate the provider without sending any requests. A copy of the worker source is included for inspection. Deployment metadata and credentials stay outside this repository.

The [TypeScript terminal](../frontend/terminal/README.md) calls the worker in memory without passing identity or secrets. Its optional advisor uses the OpenRouter agent SDK on a fixed synthetic packet only when the operator requests `--advise`. Both clients validate a choice against local options. The local evidence service is separate.

## Local service contracts

These internal routes belong to the existing edge application. The [factory](../backend/app/main.py) registers handlers and builds [local services](../backend/app/services.py). [Access checks](../backend/app/api/guards.py) limit operations to authorized roles and approved scopes.

| Module | Selected routes | Responsibility |
| --- | --- | --- |
| [System](../backend/app/api/system.py) | `GET /v1/system/status`, `GET /v1/vision/readiness` | Report configuration, release and model availability. |
| [Cases](../backend/app/api/cases.py) | `POST /v1/cases/evaluate` | Evaluate a scoped case against the applicable rules. |
| [Vision](../backend/app/api/vision.py) | `POST /v1/vision/analyze` | Verify an approved capture, run the authorized ONNX artifact and apply evidence checks. |
| [Evidence](../backend/app/api/evidence.py) | `POST /v1/evidence/search` | Return eligible matches and a release identifier. |
| [Ingestion](../backend/app/api/evidence.py) | `POST /v1/evidence/sops`, `POST /v1/evidence/incidents` | Index approved material with separate write permission. |
| [Review](../backend/app/api/reviews.py) | `POST /v1/reviews`, `GET /v1/reviews/{review_id}`, `POST` to the review's `/approve` and `/commit` routes | Keep proposal, approval and recording distinct. |

The [shared retrieval code](../backend/app/rag/retrieval.py) checks approved policy IDs, jurisdiction, basin and effective dates before retrieval. It checks the returned matches again. Evidence search and vision review use the same checks. [LangChain](../src/hydroshield/agents/langchain.py) can query the local API and verifies scope and requested IDs. There is no extra RAG server.

## Optional research tools

The [typed reviewer](../src/hydroshield/agents/pretraining.py) checks the data, split, model and authorization before a training run. It stays separate from intake rule execution. [LangGraph](../src/hydroshield/agents/graph.py) and [Google ADK](../src/hydroshield/agents/adk.py) support isolated workflow comparisons. Google SDK and hosted providers are optional. No framework may remove a blocker.

The [LangChain building blocks](../src/hydroshield/agents/langchain.py) wrap the reviewer and the existing authenticated loopback evidence client. `build_reviewer().invoke(payload)` returns the same decision as direct Python. For an authorized running service, use the following inside an async function. Set the client token in the server process and keep external tracing disabled when processing local records.

```python
from hydroshield.agents.langchain import build_evidence_lookup
from hydroshield.mcp_client import HydroShieldApiClient

async def lookup(scoped_query):
    client = HydroShieldApiClient.from_env()
    return await build_evidence_lookup(client).ainvoke(scoped_query)
```

The query requires `query_text`, `basin_id`, `jurisdiction` and a timezone-aware `case_time_utc`. The wrapper rejects redirects, scope mismatches and inconsistent result counts. It exposes no ingestion, approval or commit action. See the [offline contract tests](../tests/test_langchain_blocks.py).
