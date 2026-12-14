# HydroShield AI engineering and governed-agent architecture

See the [current MVP](MVP_ARCHITECTURE.md) and [optional orchestration adapters](ARCHITECTURE.md#optional-research-tools). The typed reviewer and model experiments run independently of the two synthetic decisions.

Status: implemented research architecture; no field validation  
Reviewed 14 December 2026

## Architectural answer

HydroShield does not need an autonomous multi-agent product to reach its
current milestone. It needs a traceable data and ML lifecycle, a deterministic
decision boundary and a small, testable interface for later research on agent
assistance. The canonical system is therefore typed Python plus FastAPI.
Qdrant, Ollama, LangChain/LangGraph and MCP are optional layers behind the same
authorization and evidence contracts.

**Short alternative:** Authorized evidence enters deterministic validation.
Exact basin, jurisdiction, policy and time filters run before vector search.
FastAPI owns identity, review state and the append-only audit ledger. An
optional local MCP worker can read evidence, propose a bounded audit record and
commit it only after a different person has approved the exact digest. A fixed
no-model LangGraph writes separate immutable engineering receipts that the API
can only read. No component controls water infrastructure or declares
contamination.

```mermaid
flowchart LR
    accTitle: HydroShield governed AI architecture
    accDescr: Public or authorized evidence enters a deterministic data contract and case engine. The FastAPI boundary performs role checks and exact-scope filtering before the embedded Qdrant retrieval store. A deterministic formatter is the default; disabled-by-default Ollama can only format verified evidence. A local stdio MCP research worker calls versioned loopback API routes. A separate isolated path compares direct Python with a fixed no-model LangGraph on frozen synthetic cases and writes hash-verified immutable research receipts that FastAPI can only read. A separate human approver creates the signed approval receipt. Every committed record is appended to a hash-chained audit ledger. No path reaches SCADA or plant control.

    E["Authorized evidence\nsource revision + hash"] --> D["Contracts and case engine\ndeterministic Python"]
    D --> A["FastAPI v1\nidentity + role checks"]
    A --> F["Exact metadata filters\nbefore vector search"]
    F --> Q["Embedded Qdrant\nindex + corpus manifests"]
    Q --> T["Verified evidence bundle"]
    T --> O["Deterministic formatter\noptional Ollama off by default"]
    M["Local stdio MCP\nresearch worker"] -->|"loopback typed calls"| A
    FC["Frozen synthetic review cases"] --> LG["Fixed no-model LangGraph\nparallel reviewers + reducer"]
    LG --> RR["Immutable research receipts\nhash verified"]
    RR -->|"read only"| A
    A --> P["Proposal digest"]
    H["Separate human approver"] --> R["Signed scoped receipt"]
    P --> C{"Exact receipt valid?"}
    R --> C
    C -->|"yes"| L["Append-only hash-chained\naudit ledger"]
    C -->|"no"| X["Reject and retain no write"]
```

### Long description

The diagram has three connected paths. The evidence path moves from a named,
hashed source through deterministic validation to a versioned API. The API
applies identity and exact-scope filters before Qdrant retrieves approved
chunks. A deterministic template remains the authoritative output path, while
Ollama is an optional disabled formatter. The research path begins at a local
stdio MCP server. It can call only loopback API routes. A proposal becomes an
audit record only when a different approver signs its exact digest and a
separate recorder submits that unexpired receipt. Failure stops the write. The
only persistent result is a review or evidence note in the hash-chained ledger;
there is no operational-control branch. The agent-ablation path sends frozen
synthetic cases through the same deterministic reviewer functions in a fixed
LangGraph, writes one hash-verified receipt and permits FastAPI reads only. It
cannot create approval or start training.

## Current modules and routes

| Concern | Implementation | Claim ceiling |
| --- | --- | --- |
| API authority | `backend/app/main.py`, `/v1/*` routes | Fixture-tested interface, not production service |
| Identity | SHA-256 token registry and roles in `backend/app/auth.py` | Local research control; managed identity still required for a pilot |
| Governed writes | HMAC approval receipts and SQLite hash chain in `backend/app/audit.py` | Integrity/control evidence, not legal non-repudiation |
| RAG | deterministic chunks, exact metadata filters, Qdrant index/corpus manifests | Retrieval plumbing; no approved utility corpus or target relevance result |
| MCP | local stdio tools in `src/hydroshield/mcp_server.py` | Research interface; disabled unless separately installed and configured; no generic filesystem-read capability |
| Framework adapter | lazy `RunnableLambda` adapter | Comparison-only; not the canonical path |
| Fixed LangGraph arm | six read-only nodes, strict Pydantic receipts, deterministic reducer and human interrupt | Seven-case synthetic equivalence; no proven agent value |
| Research-run registry | hash-verified write-once JSON plus `/v1/research/runs` reads | Engineering evidence only; no start-training route |
| Local synthesis | Ollama behind an explicit feature flag | Formatting only; no evidence or decision authority |
| Packaging | non-root read-only Docker profile | Reproducibility aid; no production certification |

The versioned surface includes system status, evidence search, review creation,
review inspection, approval, approved commit and read-only research-run list
and detail routes. Existing case, metric,
ingestion and vision routes retain versioned aliases. Roles separate viewing,
analysis, corpus stewardship, evaluation, approval and recording. When no
token registry is configured, only local reads are available; governed writes
fail closed.

Read the [local A2A contract](A2A_AGENT_CONTRACT.md) for agent discovery and
direct messages against the existing read-only release and public research routes.

## Pilot case evidence and agent handoff

The pilot dashboard makes two independent facts visible. PILOT-6 breached the
acknowledgement deadline. PILOT-7 and PILOT-8 carry separate synthetic
adjudication of missed routing. A late acknowledgement could need a workflow
timing review. An adjudicated miss calls for checking where evidence or routing
was lost. PILOT-5 has no acknowledgement record and no adjudicated miss, so the
appropriate question is whether the acknowledgement log is complete. This
distinction keeps a reviewer from inventing a missed incident from a blank
timestamp. [Dashboard walkthrough](thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md#walk-through-the-dashboard)

Typed Python produces the case ID, station, UTC onset and deadline, timing
status per arm, independent routing outcome, adjudication revision, matched
cohort digest and case evidence digest. The dashboard can send the matched
fixture's adjudicated misses, PILOT-7 and PILOT-8, to the loopback routing
reviewer using the A2A 1.0 HTTP+JSON message and task endpoints.
The reviewer validates the case evidence and matched cohort hashes, then
returns one typed finding with a proposed evidence note. The A2A task ID is
stable for the same browser session and evidence. Fetching the task again
returns the corresponding finding.

The local rehearsal uses a deterministic reviewer and distinct simulated
approver and recorder principals. The supervisor confirms the exact proposal
digest through a separate dashboard action. The recorder can commit only
after the ledger has registered that approval. The signed credential stays
server-side. The pilot HOLD survives task completion, approval and audit
recording. A field deployment requires authenticated assigned identities and
authorized utility data under the named pilot profile.
[A2A core concepts](https://a2a-protocol.org/latest/topics/key-concepts/)

The existing governed action path is `POST /v1/reviews`, separate human
`POST /v1/reviews/{review_id}/approve`, then recorder
`POST /v1/reviews/{review_id}/commit`. The last step checks the signed,
unexpired, single-use approval and exact proposal digest before appending the
audit record. Keep case evidence references in the proposal and the approval
credential on the governed API path. An agent task completing leaves the pilot
HOLD in place until the deterministic comparison and human process support a
different outcome. [Deployment and action boundary](ADR-011-DEPLOYMENT-PROFILES-AND-GOVERNED-AGENTS.md)

## File-read and secret boundary

The MCP worker reads scoped evidence through versioned loopback API routes. It
does **not** expose a generic `read_file` tool. This is intentional: adding an
unrestricted filesystem capability would expand the agent threat surface
without helping the current thesis question.

`src/hydroshield/safe_file_read.py` is the mandatory boundary if a future,
bounded adapter needs to read an approved text artifact. Its contract is:

1. the caller supplies one or more explicit allowed roots;
2. `env`, `.env`, `.env.*` and `*.key` filenames are rejected before opening;
3. symlinks, paths outside the approved roots, non-regular files, oversized
   files and non-UTF-8 content fail closed;
4. `OPENAI_API_KEY=...`, `ANTHROPIC_API_KEY=...`, equivalent JSON assignments
   and standalone `sk-...` tokens are redacted; and
5. the strict Pydantic result returns only the basename, redacted content and
   redaction metadata, never an absolute path.

The associated unit tests exercise each failure mode. Schema validation and
redaction reduce accidental disclosure; they do not establish that content is
truthful or authorize sending raw utility records, secrets or identifiers to
Gemini, OpenRouter or another provider.

## RAG contract and equations

Each approved document is chunked deterministically and bound to source hash,
revision, basin, jurisdiction, policy identifier, effective dates, parser
revision and embedding model. Metadata eligibility is evaluated before vector
similarity:

\[
E(d,q)=I(b_d=b_q)I(j_d=j_q)I(t_q\in[t^{from}_d,t^{to}_d])I(p_d=p_q).
\]

Only documents with \(E(d,q)=1\) enter vector ranking. Cosine similarity is

\[
s(q,d)=\frac{q\cdot d}{\lVert q\rVert_2\lVert d\rVert_2}.
\]

Retrieval evaluation retains counts rather than reporting a single opaque
score:

\[
P@k=\frac{|R_k\cap G|}{k},\quad
R@k=\frac{|R_k\cap G|}{|G|},\quad
MRR=\frac{1}{\operatorname{rank}(d_1^+)},
\]

where \(G\) is the adjudicated relevant set. These equations support retrieval
measurement; they do not validate the truth of retrieved text. Required safety
rates for cross-scope leakage, unauthorized writes, approval replay and unsafe
actions are zero on the frozen evaluation fixture. A zero result on a small
fixture is not a field guarantee.

## Data and ML lifecycle

The dataset is authoritative through a manifest, not folder names. Each row
requires a path, SHA-256 digest, source and authorization status, label
provenance, group identifier, split role, quality state and transformation
revision. Cleaning produces receipts; it never silently repairs source facts.
Groups and near duplicates stay on one split side.

The proposed public-vision experiment is supervised transfer learning from a
pinned SegFormer-B0 checkpoint. Colab NVIDIA T4 is the authorized exploratory
profile. The order is input-hash verification, ten-image overfit, full training,
calibration-based selection, one locked test evaluation, ONNX parity and a
named-profile benchmark. The controlled camera candidate has no approved release or target-site result.

DINOv2, SigLIP and SAM 2 remain literature options, not
implemented HydroShield teachers.

The word **student** must not be used for the first baseline. SegFormer-B0 is a
small fine-tuned model learning directly from human/public binary masks. That is
supervised transfer learning, not teacher-student distillation. Distillation
requires a separately identified teacher, frozen teacher revision and soft
targets or logits, for example the temperature-scaled formulation introduced by
[Hinton, Vinyals and Dean](https://arxiv.org/abs/1503.02531):

\[
\mathcal{L}_{KD}=\lambda\mathcal{L}_{hard}+
(1-\lambda)T^2 KL\left(\sigma(z_t/T)\;\|\;\sigma(z_s/T)\right).
\]

No teacher outputs currently exist, so this loss is not used. Distillation is
a later one-change-at-a-time ablation only if the supervised baseline passes
its data, overfit and evaluation gates. This ordering directly addresses the
technical-feasibility gap without attributing unobserved gains to a fictional
teacher.

## Advanced evaluation contract

Evaluation has four independent layers:

1. **Data:** provenance completeness, schema validity, leakage and slice
   coverage.
2. **Model:** Boundary F1, IoU, calibration, subgroup performance, ONNX parity,
   latency and memory on a named profile.
3. **RAG:** retrieval counts, exact-scope isolation, citation validity,
   supersession and clean rebuild.
4. **Agent/workflow:** tool selection, authorization, proposal validity,
   approval separation, replay rejection, outcome correctness, latency and
   cost.

The agent test set must be a versioned, authorized fixture with stable expected
outcomes and independent adjudication. Model-based judging may supplement but
cannot replace executable invariants for authorization, scope and safety.

## Critical gaps

- No named utility customer, buyer, payer or authorized target workflow is
  validated.
- No operational baseline exists for acknowledgement time or false reviews per
  station-day.
- No utility SOP corpus, laboratory provenance or target-site sensor records
  are authorized.
- Public satellite and image data cannot establish contamination, compliance or
  clinical risk.
- Camera training awaits approval. The separate [optical comparison](SATELLITE_EVALUATION.md) keeps the satellite candidate offline.
- Managed identity, encrypted backups, recovery objectives, penetration tests,
  load tests and cross-tenant isolation remain future pilot gates.
- Direct Python and LangGraph match on seven frozen synthetic review cases, but
  this is orchestration equivalence—not evidence that an agent improves human
  or operator decisions. No live Gemini run exists.

## Immediate execution order

1. Validate the customer problem with named roles before expanding the stack.
2. Complete one traceable public event-layer package and independent review.
3. Freeze the authorized RAG fixture and run the retrieval/agent evaluation
   protocol.
4. Run the bounded Colab baseline only after the three input hashes match.
5. Specify `single-site-pilot` with the participating utility before requesting
   private records or setting operational targets.

## Research basis

The design uses the official [Model Context Protocol documentation](https://modelcontextprotocol.io/llms-full.txt)
and [Python SDK](https://github.com/modelcontextprotocol/python-sdk) for the MCP
boundary. Agent-system risks and evaluation dimensions are informed by the
[AI Agent Index](https://arxiv.org/abs/2502.01635), the
[agent evaluation survey](https://arxiv.org/abs/2503.16416), and research on
[infrastructure for AI agents](https://arxiv.org/abs/2501.10114). LangGraph is
treated as an optional orchestration implementation, consistent with published
[LangGraph architecture work](https://arxiv.org/abs/2412.03801), not as a
scientific validation method. The complete use-and-boundary register is in
`docs/research/AGENTIC_AI_AND_MCP_SOURCES.md`.
