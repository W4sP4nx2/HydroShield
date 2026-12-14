# HydroShield technical guide

This is the compact build-and-run guide for the current thesis MVP. It explains
the two connected pipelines, the backend, the review interfaces, the model
boundary, and the evidence needed before the project can be called data-ready,
model-ready, or pilot-ready.

HydroShield is a read-only decision-support system. It does not identify a
contaminant from an image, declare drinking-water compliance, or control plant
equipment. The canonical product boundary is in
[`PRODUCT_REQUIREMENTS.md`](PRODUCT_REQUIREMENTS.md), and the critical handoff
decision is in
[`ADR-004`](ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md).

## Architecture decision and pattern

The MVP uses two patterns and one hard connector:

1. **Pipeline A uses pipes and filters.** Each offline stage accepts a
   revision-bound artifact, performs one deterministic check or transformation,
   and emits a new artifact or a `HOLD` result.
2. **Pipeline B uses a fail-closed layered service.** HTTP validation, release
   validation, exact-scope case logic, retrieval, optional formatting, and
   operator review remain separate layers.
3. **A signed release bundle is the only automatic connector.** Notebooks,
   model files, Gemini output, and pilot records cannot bypass it.

This avoids a workflow platform, feature store, online-learning loop, second
model server, or agent control plane. Pilot findings can begin a new Pipeline A
revision only after human review.

The canonical visual is
[`DIAGRAMS.md`, Figure 0](../DIAGRAMS.md#figure-0-two-connected-pipelines).
It follows the W3C complex-image pattern: a short alternative identifies the
diagram, Mermaid supplies `accTitle` and `accDescr`, and an adjacent structured
long description preserves the nodes, direction, indicators, and conclusion.

## Sector map

| Sector | Why it exists | Result | Indicators | Current state |
| --- | --- | --- | --- | --- |
| Authority and inventory | Proves the project may use each source and freezes what was received. | Source inventory, hashes, dictionaries, rights record | Expected/observed counts, missing sources, hash failures | Schema and fixtures exist; target authority and inventory do not. |
| Data qualification | Stops invalid, duplicate, cross-scope, or leaking records before fitting. | Canonical source tables, quarantine table, grouped split, equation receipt | Completeness, validity, duplicate count, group leakage `L=0`, diagnostic PSI | Code is fixture-tested; no authorized target receipt exists. |
| Baseline and optional model | Uses the smallest method that answers the approved problem. | Frozen robust rules, or a justified calibrated model candidate | Recall, review burden, slice errors; optional IoU/Boundary F1 | Robust-rule path exists; target calibration and trained vision artifact do not. |
| Evaluation and promotion | Keeps development scores from becoming a deployment claim. | Grouped evaluation, parity report, target-Mac benchmark, approval | Calibration, ONNX parity, p50/p95 latency, peak RSS, failure cases | Utilities/tests exist; target artifact and whole-path benchmark are missing. |
| Release connector | Binds every approved revision and prevents direct notebook-to-service copying. | Signed release bundle and release ID | Signature, hashes, scope, policy and runtime compatibility | Validation and tamper tests exist; no target approved bundle exists. |
| Runtime case service | Produces a scoped possible-incident case without making a contamination claim. | Revision-linked case receipt | Accepted/held cases, scope failures, service errors and latency | FastAPI path is fixture-tested and starts health-only without a valid bundle. |
| Scoped RAG and formatter | Retrieves current approved evidence without embedding policy into model weights. | Cited SOP evidence and an optional constrained operator card | Exact-scope accuracy, retrieval score, citation/action validity, unsupported-claim rate | Components exist; approved corpus, authenticated ingestion, index lineage and pilot evidence are missing. |
| Operator and pilot measurement | Keeps authority with a person and tests the thesis outcomes. | Acknowledgement/disposition records and frozen pilot metric table | Median/p90 acknowledgement time, coverage, false/total reviews per eligible station-day, missed events | Arithmetic is tested; baseline, shadow records and operator workflow are missing. |

## Pipeline contracts

### Pipeline A: authorized evidence to release candidate

**Input:** written authority, immutable source inventory, source dictionaries,
pre-registered grouping and holdout protocol, code revision, policy snapshot and
runtime profile.

**Stages:** inventory and hash check → source contracts and quarantine →
canonical tables → equation/leakage receipt → transparent baseline or justified
model → grouped evaluation and calibration → target-Mac benchmark → human
promotion.

**Output:** a signed release bundle containing hashes and revisions for the
detector/model, calibration, evaluation, preprocessing, policy, approved scope,
runtime profile, feature flags and approval.

**Hold:** missing authority, invalid contract, leakage, missing evaluation,
unacceptable review burden, parity/resource failure, or absent approval.

### Pipeline B: approved release to pilot evidence

**Input:** valid signed bundle, exact-scope source references, effective approved
SOP evidence, operator identity, eligible station-days and frozen pilot protocol.

**Stages:** release gate → source/scope validation → deterministic case
evaluation → optional approved retrieval/formatting → operator acknowledgement
and disposition → frozen metric table.

**Output:** case receipts, cited operator records, acknowledgements/dispositions,
and the two thesis outcomes with their independent denominators.

**Hold:** invalid release, missing trigger, stale or cross-scope evidence,
unsupported citation/action, unavailable operator route, workload breach, or
failed runtime/recovery gate.

## Backend overview

[Service setup](../backend/app/main.py) connects the [route modules](../backend/app/api) to [services](../backend/app/services.py). The [API map](ARCHITECTURE.md) describes the versioned case, vision, evidence, ingestion and review operations. Inspect [access checks](../backend/app/auth.py) before wiring clients. Local read-only behavior without a registry does not confer permission to write. Governed changes require authorized roles and scope.

## Frontend overview

The [dashboard](../frontend/demo) runs locally. The [hosted worker](../frontend/site/worker.js) exposes a single synthetic demo endpoint. The [TypeScript terminal](../frontend/terminal/README.md) reuses that handler in memory. Neither client needs external advice. Configure any hosted key as a server secret and terminal credentials only in the calling process.

## Model and intelligence boundaries

The [camera reference](BASELINE.md) and [optical study](SATELLITE_EVALUATION.md) have separate labels and scores. Neither can determine a utility case. The [retrieval module](../backend/app/rag/retrieval.py) filters released procedures before search and validates matches. The [local replay](LOCAL_REPLAY.md) demonstrates evidence and optional Ollama formatting. Python controls the process. LangChain, LangGraph, Google ADK and provider SDKs are optional research tools.

## How to run this project

### 1. Try the two cases

Follow the [terminal instructions](../frontend/terminal/README.md). Use `/review 2` to inspect a missing reading.

### 2. Run the local evidence proof

Use the [Python setup](../README.md#start-with-the-local-demo), then [verify the checkout](../README.md#verify-a-checkout). Keep this development environment separate from the service.

### 3. Optional research dependencies

Use [research requirements](../backend/requirements-agent-research.txt) for LangChain and LangGraph. The [isolated agent environment](notebooks/requirements-agents.txt) supports separate advisory experiments. Keep external tracing off for local records.

### 4. Start the edge API

Use a separate environment so Torch and Transformers cannot enter the service:

```bash
python3.12 -m venv .venv-edge
source .venv-edge/bin/activate
python -m pip install --upgrade pip
python -m pip install -r backend/requirements-edge.txt
PYTHONPATH=src python -m uvicorn backend.app.main:app \
  --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
curl http://127.0.0.1:8000/health
curl -i http://127.0.0.1:8000/ready
```

With no approved release bundle, the correct result is `200 NOT_READY` from
`/health` and `503` from `/ready`. Full case or model analysis must remain
disabled.

Startup does not automatically download an ONNX model or Ollama model. The
first approved FastEmbed retrieval may download its configured embedding model.
If the release later enables local formatting, install Ollama separately and
explicitly pull the reviewed model, for example `ollama pull qwen2.5:1.5b`.

## Critical gaps, including implemented-but-unproven paths

| Priority | Gap | Why the current code is not enough | Evidence that closes it |
| ---: | --- | --- | --- |
| 0 | Target authority and source inventory | Contracts cannot prove that data use is permitted or complete. | Signed scope, immutable inventory, dictionaries and target receipt. |
| 0 | Time-aligned target outcomes | Public tables do not contain trustworthy incident onset, acknowledgement, disposition and eligible-day denominators. | Permissioned grouped replay package and frozen pilot definitions. |
| 0 | Approved release artifacts | Release validation is implemented, but there is no target detector/model, policy snapshot, evaluation, calibration or approved bundle. | Signed target bundle whose referenced hashes all verify. |
| 0 | Operator frontend and identity | Synthetic review interfaces and local role checks exist. | Verify named users, revocation, assignment and durable audit at the pilot site. |
| 1 | RAG corpus and ingestion assurance | Scope filtering exists, but no approved effective SOP corpus, authenticated ingestion, revocation or index-lineage proof exists. | Corpus inventory, hash/effective-date checks, role-gated ingestion and retrieval/citation evaluation. |
| 1 | Whole-path 8 GB Mac evidence | Lazy imports and unit tests do not prove the memory or latency claim. | Cold/warm p50/p95, peak RSS, swap, failure and recovery report on the named Mac. |
| 1 | Optional vision evidence | Preprocessing, metrics and endpoint exist, but no target masks, trained artifact, grouped holdout or parity result exists. | Ten-image overfit, grouped scorecard, calibration, ONNX parity and resource receipt. |
| 1 | Pilot proof | Metric functions work on fixtures but do not show climate-resilience impact. | Frozen baseline/shadow tables reporting time, coverage, burden, misses and stop-rule outcomes. |

The immediate thesis dependency is target authority plus a small permissioned
schema/replay sample. More public datasets, a larger LLM, agent orchestration,
QLoRA, or a frontend framework do not close that gap.

## Readiness checklist

### Data-ready

- [ ] Written authority and retention rules name every source and environment.
- [ ] Inventory hashes, dictionaries, expected counts and UTC rules are frozen.
- [ ] Source contracts emit accepted and quarantined rows with reasons.
- [ ] Grouped split has zero station/site/event leakage and immutable holdout.
- [ ] Completeness, validity, duplicates and shift receipt is revision-bound.

### Model/release-ready

- [ ] Transparent baseline and workload trade-off are recorded first.
- [ ] Optional model is justified by an approved ablation and target data.
- [ ] Grouped metrics, calibration, slices and failure cases are frozen.
- [ ] ONNX/reference parity and target-Mac resource checks pass when applicable.
- [ ] Human approver signs one complete release bundle.

### Service/pilot-ready

- [ ] `GET /ready` passes only for that bundle and approved scope.
- [ ] Named identity, RBAC, revocation, body/rate limits and durable audit exist.
- [ ] SOP ingestion, lineage, currency, scope, citations and actions are tested.
- [ ] Operator review, acknowledgement, disposition and fallback are rehearsed.
- [ ] Baseline, eligible days, workload budget and safety stop rules are frozen.
- [ ] Backup/restore and availability evidence meet the written pilot gate.

## Verification commands

```bash
pytest -q tests/test_documentation_links.py
pytest -q
```

These checks prove code and documentation behavior against fixtures. They do
not prove target data quality, model accuracy, security certification, utility
approval, or field impact.
