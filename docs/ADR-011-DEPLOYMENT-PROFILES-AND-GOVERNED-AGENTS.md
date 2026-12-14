# ADR-011: deployment profiles and governed agent boundary

Status: accepted; supersedes the fixed-device parts of ADR-001, ADR-003 and ADR-004  
Date: 2026-11-30

## Context

Earlier records treated an 8 GB Mac as the product deployment target. That
machine remains a useful development and benchmark environment, but it is not a
validated customer requirement. Binding the product to one laptop before a
buyer, site, workload and security environment are known would turn a local
constraint into an unsupported product decision.

The repository also needs a clear boundary between deterministic evidence
processing and optional probabilistic orchestration. Vector search, an LLM or
an agent must not become a shortcut around authorization, source scope or human
approval.

## Decision

HydroShield uses named deployment profiles. A profile is accepted only when it
states the device or service class, data authority, stations, corpus size,
concurrency, latency and availability objectives, peak memory and swap,
security boundary, retention, recovery objectives and measured results.

| Profile | Purpose | Current state |
| --- | --- | --- |
| `local-research` | Public/fixture data, notebooks, API and deterministic tests on a developer machine | Implemented; not a pilot profile |
| `gpu-experiment` | Authorized Colab NVIDIA T4 segmentation experiment with revision-bound inputs and outputs | Prepared; training has not run |
| `single-site-pilot` | Future read-only utility deployment inside an approved environment | Not specified or authorized |
| `managed-multisite` | Future isolated service for more than one utility | Outside current scope |

The 8 GB Mac may be measured under `local-research`; it is no longer a
universal product acceptance criterion. No profile inherits another profile's
evidence.

The FastAPI service remains the canonical authority boundary. Direct typed
Python services are the default orchestration path. Qdrant retrieval is
metadata-filtered before vector search. Ollama is disabled by default and, when
enabled, may format only approved evidence. LangChain/LangGraph is an optional
research adapter, not a runtime dependency. A local MCP server uses stdio and
calls only loopback, versioned API routes with a server-held credential.

Digitally mutating actions are limited to review status and audit records.
They require separate creator, approver and recorder roles, a signed,
scope-bound, expiring approval receipt, an exact proposal digest and an
append-only hash-chained ledger. The MCP server exposes proposal and approved
commit tools but no approval tool. It exposes no SCADA, plant-control, sampling,
public-warning or treatment action.

## Consequences

- Docker is a reproducible packaging profile, not evidence of production
  readiness.
- Research-agent evaluation must include authorization, cross-scope leakage,
  prompt injection, citation, approval replay and unavailable-dependency tests.
- A customer profile cannot be claimed until a named organization supplies the
  workload, security, recovery and acceptance contract.
- Historical records and PDFs remain valid descriptions of earlier reasoning,
  but their fixed 8 GB statements are superseded by this decision.

## Release signing

Prepare artifact hashes before review. The release owner approves the exact
unsigned manifest bytes. The signer requires that SHA-256, verifies each
artifact against its reviewed digest and refuses to replace an existing output.
Use runtime readiness and a signed synthetic rehearsal to test the serving
profile separately.
[Release handoff](DATA_MODEL_SERVICE_READINESS.md#release-contents)

## Signed camera captures

Vision-ready deployments require a signed capture index. The index binds an
authorized station, camera, observation time and exact frame bytes to each
approved path. A legacy release without the index can still support the
release's enabled case and telemetry functions. Vision readiness and camera
inference require the new artifact on both supported routes. Utilities must
approve capture custody and incoming-frame registration before live use.
[Capture contract](DATA_MODEL_SERVICE_READINESS.md#vision-capture-contract)

## Locked research edge container

The edge Dockerfile uses a digest-pinned official Python 3.12 base and
[hash-locked Python packages](../backend/requirements-edge.lock.txt).
The dependency install runs with pip `--require-hashes` and `pip check`.
The application uses `/app/src` on the Python path so the image keeps the
edge package set and the normal Uvicorn entrypoint. The Dockerfile-specific
ignore file limits the BuildKit context to backend and source files and filters
local environment files. The local legacy-builder rehearsal used an isolated
copy of the source and backend.
The range-based [edge requirements](../backend/requirements-edge.txt) remain
the declaration for local development and lock updates.

Build the research edge image, then run the optional container smoke suite:

```bash
docker build --platform linux/arm64 -f backend/Dockerfile -t hydroshield-edge:research .
PYTHONPATH=src:. .venv/bin/python tests/run_edge_container_smoke.py \
  hydroshield-edge:research --platform linux/arm64 --output /tmp/edge-container-smoke.json
```

Choose a fresh output path. The probe uses public and generated fixtures and
runs without container networking. It verifies a non-root runtime,
dependency consistency, usable and degraded frames, rejected scope, A2A,
and readiness for compatible, incompatible and missing vision releases.
Repeat on the named target architecture when qualifying a deployment.
Measured Linux smoke checks (`outputs/EDGE_DEPENDENCY_LOCK_QA_2026-12-10.json`)

## Acceptance evidence

The current implementation is accepted only as fixture-tested architecture:
role tests, governed-write tests, retrieval-lineage tests, MCP client tests and
RAG/agent metric tests. Pilot acceptance still requires authorized target data,
a frozen baseline, a security review, recovery and capacity exercises and
human workflow validation.
