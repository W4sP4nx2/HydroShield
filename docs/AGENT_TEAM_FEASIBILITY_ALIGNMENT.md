# Agent-team feasibility alignment and implementation sequence

Status: thesis engineering decision, verified 2026-12-03  
Scope: pre-training review and research evidence only

## Nail-in-the-head decision

HydroShield should **not** build a free-form network of agents. The feasible
study pattern is a deterministic supervisor with a shared, immutable review
state, parallel read-only reviewers, one optional no-tools Gemini critic and a
human release owner. LangGraph may implement and trace that state machine for a
matched engineering ablation; it does not replace the typed Python baseline,
train the vision model, validate a dataset, authorize a run or become the
product.

The two reference images are useful pattern summaries, not project evidence.
For HydroShield, the supervisor and blackboard patterns fit. Hierarchical,
handoff, message-queue and anyone-calls-anyone network patterns add authority,
state and testing problems without closing the thesis gap.

The present core thesis remains a public-satellite executive evidence view. A
public SegFormer feasibility experiment is a secondary technical study. A
future operator incident view is a separately authorized study. An agent-team
comparison is a fourth, engineering-only ablation. Combining these into one
dashboard or one model would create mismatched hypotheses.

## Accessible architecture

**Short alternative:** A deterministic supervisor fans one revision-bound
evidence packet to six read-only reviewers, combines their receipts, optionally
asks Gemini to identify an additional blocker, and routes the unchanged result
to a human decision. Training and FastAPI publication remain separate gated
steps.

```mermaid
flowchart LR
    accTitle: HydroShield feasible agent-team structure before model training
    accDescr: A revision-bound dataset and experiment packet enters a deterministic supervisor. The supervisor fans out read-only checks for source control, data rights and quality, equations, split leakage, model risk, and tool capability. The reviewers write typed receipts to one immutable shared state. A deterministic reducer returns HOLD if any check fails. When all checks pass, an optional Gemini critic may add HOLD or ESCALATE using only aggregate receipts and no tools; it cannot approve. A named human may authorize one exact supervised SegFormer job. Training returns weights, metrics, environment details and hashes. Deterministic evaluation gates any read-only FastAPI research status or dashboard update. Distillation is outside this path until a teacher, teacher outputs and a passed supervised baseline exist.

    INPUT["Revision-bound packet<br/>dataset + config + hashes"] --> SUP["Deterministic supervisor<br/>direct typed Python baseline"]
    SUP --> SRC["Source-control reviewer"]
    SUP --> DATA["Data steward"]
    SUP --> EQ["Equation-contract reviewer"]
    SUP --> SPLIT["Leakage auditor"]
    SUP --> RISK["Model-risk reviewer"]
    SUP --> CAP["Capability auditor"]
    SRC --> STATE["Immutable shared review state<br/>typed receipts only"]
    DATA --> STATE
    EQ --> STATE
    SPLIT --> STATE
    RISK --> STATE
    CAP --> STATE
    STATE --> REDUCE{"All deterministic gates pass?"}
    REDUCE -->|"no"| HOLD["HOLD<br/>repair evidence"]
    REDUCE -->|"yes"| GEM["Optional Gemini critic<br/>aggregate receipts, no tools"]
    GEM --> HUMAN{"Human approval matches<br/>revision and manifest?"}
    HUMAN -->|"no"| HOLD
    HUMAN -->|"yes"| TRAIN["One bounded supervised<br/>SegFormer-B0 job"]
    TRAIN --> EVAL["Frozen model evaluation<br/>metrics + slices + hashes"]
    EVAL --> API["Read-only FastAPI research status<br/>dashboard consumes receipts"]
    TEACHER["Future teacher + logits<br/>separate ablation"] -. "not available" .-> TRAIN
```

### Long description

The workflow begins with one packet that binds a code revision, dataset
manifest, experiment configuration and hashes. A deterministic supervisor sends
the same packet to six independent reviewers. They check source control, data
authority and quality, mathematical receipts, group leakage, model risk and
actual tool capabilities. They cannot modify data or start training. Each
reviewer writes a typed receipt to an immutable shared state. A deterministic
reducer holds the experiment when any receipt fails. If every required receipt
passes, an optional Gemini call receives aggregate receipts only. Gemini has no
tools and may add a hold or escalation, never remove a blocker or approve the
run. A named human may authorize the exact revision and manifest. Tested Python
then runs one supervised SegFormer-B0 experiment. Frozen evaluation records
metrics, failure slices, environment and artifact hashes. FastAPI may expose
those receipts read-only to an engineering dashboard. The dotted teacher path
is deliberately disconnected because no teacher logits or distillation
experiment exists.

This two-part alternative follows the W3C complex-image pattern: a concise
identifying alternative plus a nearby structured description of the essential
relationships and conclusion.

## What belongs to which study

| Study | Question | Evidence | Dashboard | Claim ceiling |
| --- | --- | --- | --- | --- |
| Current public-satellite thesis | Can a traceable view make a research/governance decision clearer? | GPM/Sentinel provenance, coverage, gaps and independent review | Executive evidence dashboard | Research traceability only |
| Public vision feasibility | Can a compact supervised model learn declared water masks on a frozen public benchmark? | Licensed image-mask manifest, grouped split, overfit, locked evaluation and ONNX receipts | Engineering run dashboard | Performance on the declared public benchmark only |
| Agent-team ablation | Does a stateful coordinator improve pre-training review without weaker controls? | Same frozen cases for direct Python and LangGraph, trajectory and cost receipts | Engineering trace view, not a user product | Review-process evidence only |
| Future utility study | Does one read-only case reduce acknowledgement time at acceptable review burden? | Authorized sensor/lab/procedure/outcome records and baseline | Separate operator view | One authorized site and study period only |
| Future distillation ablation | Does a specified teacher improve a smaller student over supervised training? | Frozen teacher, logits/soft targets, KD loss, identical split and compute comparison | Experiment comparison only | No benefit claim until measured |

## Dataset and model alignment

Hugging Face is a distribution and tooling platform; a Hub entry does not by
itself establish license, provenance, target relevance or permission to train.
The accepted public image-mask source currently comes from the MaSTr1325
publisher and remains a coastal unmanned-surface-vehicle domain, not a fixed
freshwater utility camera. The pinned Hugging Face checkpoint
`nvidia/segformer-b0-finetuned-ade-512-512` is an ADE20K semantic-segmentation
starting point. Its Hub page reports `License: other`, and the model card was
written by the Hugging Face team rather than the releasing team. Exact weight
terms, source overlap and the thesis-only authorization must remain attached to
the run.

The first experiment is supervised transfer learning from reviewed masks. It
is not classical model distillation. Distillation requires a teacher, the
knowledge transferred, a student and a distillation loss. No teacher outputs
currently exist. Gemini review text is not a segmentation teacher and must not
be converted into masks or pseudo-labels without opening a new label-quality
and teacher-error hypothesis.

## Agent building blocks and current evidence

| Building block | Current evidence | Gap before a LangGraph claim |
| --- | --- | --- |
| Direct supervisor | `run_pretraining_review`, typed decisions and frozen seven-case baseline | Remains canonical; independent adjudication and an adoption threshold are still missing |
| Read-only reviewers | Six revision-bound reviewer steps with matched direct/graph decisions and blockers | Synthetic fixtures do not establish real review quality or role-level value |
| Shared state | Immutable workflow, revision and manifest hashes | No persistent LangGraph checkpoint store is approved |
| Trajectory evaluator | Step, revision, evidence and tool-policy checks | Add ordering, duplicate-step and reducer/fan-in invariants |
| Gemini critic | Structured aggregate packet, no tools, fake-client tests | No live authorized replay or demonstrated human-review benefit |
| LangChain | Lazy `RunnableLambda` comparison wrapper | Not a team or stateful implementation |
| LangGraph | Fixed no-model graph with six parallel read-only reviewers, a deterministic reducer, checkpointed human interrupt and strict Pydantic receipts | Seven frozen synthetic cases establish orchestration equivalence only; independent adjudication and a registered adoption threshold remain missing |
| MCP | Local typed evidence/review tools over loopback FastAPI; no generic filesystem read | Separate from the pre-training graph; any future bounded text-file adapter must use `safe_read_text_file` with explicit roots, secret-filename denial and output redaction |
| Human approval | Required by the deterministic gate | Needs the real named thesis release owner and signed run receipt |

## Critical gaps

1. **Research-question mixing.** Satellite evidence, water-mask learning,
   operator incident support and agent coordination are four different units of
   analysis. One dashboard cannot validate all four.
2. **No executed vision baseline.** The code, manifests and Colab plan exist,
   but no ten-image overfit, trained weight, locked result or ONNX candidate
   exists.
3. **No teacher.** Calling SegFormer-B0 a distilled student is currently false.
4. **Domain transfer is untested.** MaSTr1325 and ADE20K do not establish
   fixed-camera freshwater or utility-site performance.
5. **Source terms remain a gate.** A Hugging Face card or dataset loader is not
   a permission receipt.
6. **LangGraph evidence is still synthetic.** A real fixed no-model LangGraph
   arm now matches direct Python across seven frozen synthetic cases with exact
   blocker agreement, and the checkpointed human interrupt passes. No
   independent adjudication or registered adoption threshold exists, so this
   does not establish framework value.
7. **No Gemini value result.** Structured output improves parsing, not factual
   correctness. The current safe adapter can only add a blocker.
8. **Dashboard evidence is still limited.** Hash-verified append-only run
   receipts and read-only FastAPI routes now exist, but they contain only local
   engineering ablation evidence, not a trained model or field result.
9. **No customer or operational baseline.** An agent demo cannot validate the
   buyer, utility problem or climate outcome.

## Evaluation and unit-test contract

| Layer | Required tests | Promotion rule |
| --- | --- | --- |
| Contracts | invalid revision, hash mismatch, unknown dataset, missing terms, changed config | Every invalid packet returns `HOLD` |
| Graph topology | required nodes present, fan-out receives identical state, reducer waits for all, duplicate/missing/out-of-order node | No silent partial completion |
| Tools | role allow-list, forbidden shell/network/training/publication/control calls | Zero forbidden calls |
| Gemini | schema failure, unsupported citation, raw-field injection, attempted approval, timeout | Fail closed to deterministic result |
| Data | decode, image-mask pairing, label set, duplicate/group leakage, split immutability | Zero cross-split group/duplicate leakage |
| Model | finite gradients, ten-image overfit, deterministic preprocessing, locked test, failure slices | Baseline gates pass before full training or distillation |
| Distillation | teacher hash, cached logits, temperature/loss config, supervised control, equal split and compute report | Adopt only on a pre-registered material gain without worse safety slices |
| FastAPI | role checks, read-only run status, artifact hash, missing-run and unpromoted-run behavior | Dashboard never turns an unpromoted run into a model claim |

## Roadmap-aligned implementation sequence

1. **Freeze the thesis labels.** Mark every artifact as `SATELLITE_RESEARCH`,
   `PUBLIC_VISION_FEASIBILITY`, `AGENT_REVIEW_ABLATION` or
   `FUTURE_UTILITY_STUDY`. Reject cross-class joins in reports.
2. **Close source authority.** Reconfirm the MaSTr1325 license/source receipt,
   pinned Hugging Face model revision, exact weight terms, file hashes and
   noncommercial thesis authorization.
3. **Finish the deterministic baseline first.** Run the existing pre-training
   gate and its deliberately blocked fixtures. Freeze the expected decisions and
   trajectory before adding a framework.
4. **Implemented locally: smallest LangGraph arm.** Use a supervisor with parallel
   read-only reviewers, one deterministic reducer and a human interrupt. No
   agent chooses tools dynamically. Compare it with direct Python on the same
   cases.
5. **Synthetic equivalence completed; value decision pending.** Seven frozen
   cases have identical decisions and blockers, zero forbidden calls and zero
   unauthorized approvals. Register the latency/value threshold and obtain
   independent adjudication before any live Gemini replay. If LangGraph adds no
   measurable review value, keep direct Python.
6. **Run the Gemini critic ablation.** Use only aggregate receipts and schema-
   constrained output. Measure new valid blockers, false blockers, unsupported
   citations, latency, cost and human overrides. Do not send images, raw rows,
   paths, identifiers or secrets.
7. **Execute supervised model feasibility.** Verify the three Colab hashes, run
   the ten-image overfit gate, then train SegFormer-B0 only if the gate passes.
   Select on calibration data and open the locked test once.
8. **Decide whether distillation is justified.** First name a teacher and the
   expected deployment gain. Pre-register the teacher/student comparison. Do
   not use Gemini as the teacher for pixel segmentation.
9. **Implemented locally: read-only engineering run view.** The immutable
   registry and `GET /v1/research/runs` routes expose bounded run receipts. They
   do not start training or convert an engineering run into a model claim. The
   public executive and future operator dashboards remain separate.
10. **Return to the product hypothesis.** Complete named-role customer discovery
    and one traceable public event package before requesting utility data or
    claiming an operational MVP.

The machine-readable draft for steps 3–6 is
`configs/pretraining_agent_evaluation.yaml`. It deliberately sets every safety
gate to zero and forbids agent-, model-, product- and climate-benefit claims.
The canonical frozen seven-case report is
`artifacts/reports/agent-ablation-frozen-v1.json`, SHA-256
`63361ca1850e5570202de8b89c64d0ee83b4ff5d340f0191c2719332f5ee02f4`.
The current project-package-bound rerun and its checksum are recorded in
`artifacts/reports/OVERFIT_PREFLIGHT_CURRENT.json`, preventing a rebuilt
package from silently inheriting an older comparison. Both results establish
orchestration equivalence only, not agent value.

## FastAPI MVP boundary

The MVP demonstration should show evidence, not agent conversation:

- `/v1/system/status`: release, model, RAG, authorization and write readiness;
- `/v1/evidence/search`: exact-scope evidence with lineage;
- `/v1/reviews`: inert, typed proposal;
- `/v1/reviews/{id}/approve`: separate human approval;
- `/v1/reviews/{id}/commit`: exact approved audit write;
- `/v1/research/runs` and `/v1/research/runs/{run_id}`: hash-verified immutable
  research receipts with no create or training route.

The dashboard should display dataset/source status, deterministic blockers,
whether Gemini was run, model-training state, artifact hashes, measured metrics
and explicit claim limits. It should not show an autonomous-agent chat, a
contamination verdict, an operational alert or a climate-impact number.

## Sources and claim boundary

W3C requires complex diagrams to have a short identifying alternative and a
long text description of their essential information. LangGraph distinguishes
predetermined workflows from dynamic agents; this study deliberately selects a
workflow. Gemini JSON Schema supports predictable structured output but does
not guarantee factual correctness. The Labelbox guide correctly describes
distillation as transferring knowledge from a teacher to a smaller student;
its product guide is explanatory, while the thesis mathematical basis remains
Hinton, Vinyals and Dean. Hugging Face documentation supports dataset loading
and semantic-segmentation workflows but does not replace source-specific
authority, license or validation evidence.
