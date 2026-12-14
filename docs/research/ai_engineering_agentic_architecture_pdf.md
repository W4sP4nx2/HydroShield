# HydroShield AI Engineering and Governed-Agent Architecture

**Architecture review note**  
**Status:** implemented and fixture-tested research architecture; not field validation  
**Date:** 30 November 2026  
**Researcher:** LWIN NAING KYAW

## Executive decision

HydroShield should remain a deterministic, read-only evidence system at its
current thesis stage. Typed Python and FastAPI are the canonical path. Embedded
Qdrant, local Ollama, LangChain/LangGraph and MCP are optional research layers,
not proof of an advanced product. The first technical-feasibility experiment is
supervised SegFormer-B0 transfer learning from reviewed public masks. It is not
teacher-student distillation, and it has not run.

## Product and claim boundary

HydroShield currently demonstrates a traceable open-data research and
evidence-processing pipeline. It does not demonstrate contamination detection,
reduced response time, water saved, avoided illness, preserved service hours or
customer demand. Satellite imagery can provide rainfall and surface-water
context but cannot declare drinking-water safety. Qualified operators,
laboratories and health authorities retain every public-health and operational
decision.

## System layers

| Layer | Current implementation | Boundary |
| --- | --- | --- |
| Data | manifests, hashes, cleaning receipts, grouped splits | Public/fixture evidence only unless separately authorized |
| ML | SegFormer-B0 training code and Colab T4 runbook | Training has not run; no weight or performance result |
| API | versioned FastAPI routes and typed schemas | Research service, not a production utility interface |
| RAG | deterministic chunks, exact metadata filters, Qdrant manifests | No approved utility corpus or target relevance score |
| Identity | hashed token registry and least-privilege roles | Local control; managed identity remains a pilot gate |
| Audit | exact-digest approval receipts and hash-chained SQLite records | Integrity evidence, not legal non-repudiation |
| Agent | optional local stdio MCP and lazy LangChain adapter | Disabled research interface; no plant-control tools |
| Synthesis | deterministic template; optional Ollama disabled by default | Formatting only; no decision authority |
| Packaging | non-root, read-only Docker profile | Reproducibility aid, not production certification |

## Evidence and governed-write flow

1. A source enters with authority, revision, scope and SHA-256 digest.
2. Deterministic contracts reject missing or invalid evidence.
3. FastAPI authenticates a principal and checks the required role.
4. Basin, jurisdiction, policy and time eligibility are resolved before vector
   similarity.
5. Qdrant returns only approved, scoped chunks with citations and lineage.
6. A creator may propose one bounded review disposition, case status or
   evidence note.
7. A different approver signs the exact proposal digest, scope and expiry.
8. A separate recorder may commit that unchanged proposal once.
9. The ledger appends the record and previous-record digest. Expired, altered,
   replayed or self-approved requests are rejected.

There is no route to SCADA, plant equipment, treatment settings, sampling
orders, public warnings or a contamination declaration.

## RAG and evaluation mathematics

Metadata eligibility precedes ranking:

E(d,q) = I(basin_d = basin_q) I(jurisdiction_d = jurisdiction_q)
I(time_q in effective_window_d) I(policy_d = policy_q).

Only E(d,q) = 1 documents enter cosine ranking:

s(q,d) = (q dot d) / (norm(q) norm(d)).

The frozen evaluation retains counts for Precision at k, Recall at k and mean
reciprocal rank. Cross-scope leakage, unauthorized write, approval-replay
acceptance and unsafe-action rates must be zero on the fixture. A zero fixture
rate is not a field guarantee.

## Supervised baseline versus distillation

The proposed small SegFormer-B0 is not currently a student model. It learns
from reviewed binary masks using supervised transfer learning. Calling it a
student would falsely imply that a teacher generated logits or soft targets.

Knowledge distillation would require a separately identified teacher, frozen
teacher revision, output lineage and the temperature-scaled formulation of
Hinton, Vinyals and Dean at https://arxiv.org/abs/1503.02531, such as:

L_KD = lambda L_hard + (1 - lambda) T squared KL(softmax(z_teacher / T),
softmax(z_student / T)).

No teacher output exists and this equation is not used by the baseline.
Distillation is a later, one-change-at-a-time ablation only after the supervised
model passes input-hash, overfit, calibration and test gates. This ordering
closes the immediate technical-feasibility gap without inventing a teacher.

## Deployment profiles

| Profile | Decision | State |
| --- | --- | --- |
| Local research | Public/fixture API, notebooks and deterministic tests | Implemented |
| GPU experiment | Authorized Colab NVIDIA T4 segmentation run | Prepared; not run |
| Single-site pilot | Read-only use inside one approved utility environment | Not specified or authorized |
| Managed multisite | Isolated service for multiple utilities | Outside current scope |

The 8 GB Mac is one local benchmark, not a universal product requirement. Each
profile must state workload, latency, memory, security, availability, retention
and recovery evidence.

## Advanced evaluation

| Evaluation layer | Required evidence before promotion |
| --- | --- |
| Data | authorization, provenance, schema validity, group leakage, quality and slice coverage |
| Model | Boundary F1, IoU, calibration, subgroup results, ONNX parity and named-profile performance |
| RAG | retrieval counts, scope isolation, citations, supersession, poisoning and clean rebuild |
| Agent | tool selection, authorization, exact approval, replay rejection, safety, latency and cost |
| Workflow | baseline acknowledgement time, false reviews per eligible station-day and human disposition |

Model-based judges may supplement evaluation but cannot replace executable
authorization, scope and safety invariants.

## Critical gaps and next sequence

- Validate the problem with named utility roles; no customer or payer is
  confirmed.
- Complete one traceable public event-layer package and independent review.
- Obtain authorization before any utility data, SOP or operator study.
- Freeze an adjudicated RAG/MCP fixture and run the red-team protocol.
- Verify the three Colab input hashes, then run the ten-image overfit gate.
- Run full supervised training only if overfit passes; keep the locked test set
  sealed until selection ends.
- Define the single-site deployment profile before setting operational targets.

## Sources and limitations

Architecture choices follow the official Model Context Protocol documentation
at https://modelcontextprotocol.io/llms-full.txt and Python SDK at
https://github.com/modelcontextprotocol/python-sdk. Evaluation categories are
informed by the AI Agent Index at https://arxiv.org/abs/2502.01635, the agent
evaluation survey at https://arxiv.org/abs/2503.16416 and Infrastructure for AI
Agents at https://arxiv.org/abs/2501.10114. These sources justify design and
evaluation questions; they do not validate HydroShield. The full citation and
claim-boundary register is in docs/research/AGENTIC_AI_AND_MCP_SOURCES.md.
