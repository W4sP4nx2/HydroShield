# Pre-training multi-agent review and source-control gate

Status date: 2026-12-06  
Implementation status: deterministic offline gate, aggregate-only Gemini
advisory adapter, provider-neutral workflow plan and trajectory evaluator
implemented; provider SDKs are not installed in the core runtime and all live
provider calls remain disabled by default

## Data injection

The [offline data replay](SYNTHETIC_DATA_REPLAY.md) starts from the expected
schedule and raw normalized fixture observations. It validates the schema and
computes quality, split leakage and drift receipts before invoking the six
reviewers. It compares those reviewers through direct Python and fixed LangGraph
and writes a hash-bound receipt. A fixture cannot request human approval.

## Direct answer

The cited Managing Multi-Agent Teams repository informs the design.
Direct Python owns the gate. LangGraph is the primary offline orchestration
comparison. The isolated Google ADK graph matched all seven synthetic cases
across three repeats. Replay and reproduction (`outputs/HydroShield-agent-replay.md`).

HydroShield now adopts the transferable controls before model training:

- typed, revision-bound handoffs;
- separate data, leakage, model-risk, capability, and human owners;
- an actual-versus-allowed tool matrix;
- deterministic fixtures and bounded authority;
- invalidation when the Git candidate, evidence manifest, or split report changes;
- a human decision before the training command becomes permissible.

The optional `hydroshield.agentic_review` adapter sends only aggregate equation
and gate receipts to Gemini. It exposes no tools and its output contract contains
no approval action. The deterministic review and matching human approval remain
the only path to `training_permitted=true`.

`hydroshield.agentic_workflow` now supplies the SDK-neutral building blocks for
an optional ADK trial: one immutable candidate/evidence plan, a graph manifest,
actual-tool trajectory events, fail-closed conformance evaluation and a combined
disposition that can remove but never create permission. This is not a live ADK
deployment.

## Plan, prove, and adopt

**Short description:** HydroShield first plans roles and evidence, then proves a
deterministic offline review in a notebook, and adopts Google ADK only if a
measured read-only trial improves review work without weakening the training
gate.

```mermaid
flowchart LR
    accTitle: HydroShield plan to adoption path
    accDescr: Planning defines the outcome, evidence, role permissions, source-control revision, and human authority. The current implementation runs a deterministic offline notebook and typed review gate. A measured trial may add Google ADK in an isolated read-only worker. Adoption occurs only if trajectory evaluations, security controls, latency, cost, and human review improve; otherwise the deterministic workflow remains.

    subgraph PLAN["Plan"]
        P1["Define training question and baseline"]
        P2["Pin HydroShield revision and evidence hashes"]
        P3["Assign read-only review roles and human owner"]
        P1 --> P2 --> P3
    end
    subgraph DO["What we do now"]
        D1["Run deterministic data, leakage, mission and tool checks"]
        D2["Exercise HOLD and FIXTURE_PASS in local notebook"]
        D3["Require revision-matched human approval"]
        D1 --> D2 --> D3
    end
    subgraph ADOPT["How we may adopt"]
        A1["Isolated Google ADK read-only trial"]
        A2["Evaluate tool trajectory, correctness, latency, cost and leakage"]
        A3{"Measured benefit without weaker controls?"}
        A1 --> A2 --> A3
        A3 -->|Yes| A4["Pin version and promote review worker"]
        A3 -->|No| A5["Keep deterministic workflow"]
    end
    P3 --> D1
    D3 --> A1
```

### Structured text description

Planning begins by naming the training question, transparent baseline, evidence,
metrics, and stop rules. HydroShield's own Git commit and manifest hashes bind
the candidate, while a capability matrix gives agents read-only tools and leaves
approval with a human. The implemented phase runs deterministic reviews and the
local notebook, including deliberately blocked and synthetic passing fixtures.
No fixture can authorize training. A later adoption trial may install the pinned
Google ADK package in an isolated worker and replay the same cases. Adoption
requires measured improvements in review time or organizational traceability
while tool trajectory, correctness, data exposure, latency, cost, and human
authority stay within their gates. A failed trial leaves the deterministic path
unchanged.

This follows the source repository's emphasis on deterministic fixtures, typed
handoffs, scoped tools, independent checks, and human decisions. The source also
warns that schemas do not prove factual truth and configured tool lists do not
provide operating-system isolation. Those limitations are preserved here rather
than presented as solved.

## Pre-training control flow

```mermaid
flowchart TB
    accTitle: HydroShield pre-training review workflow
    accDescr: A HydroShield Git revision and hashed evidence manifest feed deterministic data, leakage, mission, and capability reviewers. Failed evidence is held. Passing notebook fixtures still cannot train. Passing production evidence requires a human approval bound to the same revision before a bounded training job may start. Google ADK is an optional isolated router and never receives a training, publication, or plant-control tool.

    GIT["HydroShield Git revision"] --> MANIFEST["Hashed evidence manifest"]
    MANIFEST --> DATA["Data steward: rights, contracts, scope"]
    MANIFEST --> SPLIT["Leakage auditor: facility and time groups"]
    MANIFEST --> RISK["Model-risk reviewer: baseline, metric, stop rules"]
    MANIFEST --> TOOLS["Capability auditor: actual tools vs allow-list"]
    DATA --> DECISION["Typed PretrainingDecision"]
    SPLIT --> DECISION
    RISK --> DECISION
    TOOLS --> DECISION
    DECISION -->|Any blocker| HOLD["HOLD and repair evidence"]
    DECISION -->|Notebook fixture passes| FIXTURE["FIXTURE_PASS; training forbidden"]
    DECISION -->|Production evidence passes| HUMAN{"Human approval matches revision?"}
    HUMAN -->|No| WAIT["READY_FOR_HUMAN_APPROVAL"]
    HUMAN -->|Yes| TRAIN["APPROVED_TO_TRAIN bounded job"]
    ADK["Optional Google ADK review worker"] -. "read-only routing only" .-> DECISION
    ADK -. "never owns" .-> TRAIN
```

### Structured text description

The input is HydroShield's own committed revision, not the external teaching
repository. A manifest hash binds the candidate to its authorization, source
contracts, split audit, mission, outputs, and tool matrix. Six deterministic
checks examine the same candidate through separate contracts. Any failed
check produces `HOLD`. A synthetic notebook fixture can produce `FIXTURE_PASS`,
but that status explicitly keeps `training_permitted=false`. Production evidence
that passes all checks becomes `READY_FOR_HUMAN_APPROVAL`. Only a named human
approval carrying the same candidate revision produces `APPROVED_TO_TRAIN`.
Optional Google ADK orchestration sits outside this authority boundary and has
read-only evidence tools.

## What is implemented

| Building block | Current implementation | Authority |
| --- | --- | --- |
| Contract before handoff | `hydroshield.pretraining_review` returns a typed, serializable decision | Can hold; cannot train by itself |
| Data steward | Reuses the hard `assess_data_readiness` gate | Read-only review |
| Leakage auditor | Requires zero group, duplicate, and pre-split-transform leakage | Read-only review |
| Model-risk reviewer | Checks mission, baseline, metric, compute authorization, cost, stop rules and outputs | Read-only review |
| Capability auditor | Compares actual role tools with a four-tool allow-list and explicit deny-list | Read-only review |
| Source-control reviewer | Requires a clean HydroShield revision and evidence-manifest SHA-256 | Read-only review |
| Release manager | Requires a named, timestamped approval bound to the candidate revision | May approve the exact candidate only |
| Google ADK | Version-pinned manifest and completed model-free fixture replay | Research only |
| Gemini advisory | `hydroshield.agentic_review` safe packet, structured JSON schema, local validation and fake-client tests | May add `HOLD` or `ESCALATE`; can never authorize |
| Workflow and trajectory contract | `hydroshield.agentic_workflow` revision/evidence binding, graph manifest, actual-tool checks and fail-closed combination | SDK-neutral plan for the optional research worker |
| Equation contract reviewer | Recomputes a revision-bound receipt containing completeness, validity, zero group leakage and diagnostic-only PSI | Hard pre-training hold on failure or tampering |

The allowed agent tools are `read_config`, `read_report`, `hash_artifact`, and
`record_review`. Agents never receive `start_training`, `write_data`,
`network_fetch`, `shell`, `publish_artifact`, or `plant_control`.

## Why use it before training?

The review is useful before any GPU or TPU expense because it can reject an
experiment for data rights, leakage, stale evidence, an undefined metric, an
unauthorized compute location, a dirty revision, or excessive agent authority.
It cannot improve labels, create missing sites, prove a water-quality claim, or
make an unsuitable dataset suitable.

The active HydroShield order remains:

1. source-control and authorization receipt;
2. data contracts and EDA;
3. grouped split and leakage audit;
4. CPU rule/robust baseline;
5. pre-training multi-review decision;
6. human approval of the exact revision;
7. optional accelerator training;
8. frozen evaluation, signed release, and health-gated service.

### Why it helps computation without pretending to be the compute engine

Agents help with **computational coordination**, not numerical acceleration.
They can assign independent, read-only jobs such as manifest hashing, schema
validation, split-overlap checks, missingness reports, calibration review, and
artifact comparison to separately accountable reviewers. The underlying Python,
SQL, NumPy, scikit-learn, PyTorch, or accelerator runtime still performs every
calculation.

If independent reviews take times $t_1,\ldots,t_k$, a sequential coordinator
has review latency approximately

\[
T_{seq}=\sum_{i=1}^{k}t_i,
\]

while safe parallel fan-out can approach

\[
T_{parallel}=\max_i(t_i)+T_{orchestration}.
\]

That reduction applies only when reviewers do not mutate shared state and each
writes to a unique result key. Training time remains

\[
T_{total}=T_{review}+T_{queue}+T_{train}+T_{evaluate};
\]

ADK may reduce $T_{review}$, but it does not reduce $T_{train}$ unless the
actual data loader, batch shape, precision, compiler, GPU/TPU topology, or
training algorithm changes. Adding LLM reviewers can instead increase tokens,
latency, failure modes, and correlated mistakes. HydroShield therefore keeps the
five fast deterministic checks local and considers live agents only when the
evidence volume or organizational review load justifies them.

### Control plane versus compute plane

**Short description:** Optional agents inspect and route revision-bound evidence
in the control plane; deterministic training code alone operates the authorized
accelerator in the compute plane, and returned artifacts must pass evaluation and
human release.

```mermaid
flowchart LR
    accTitle: Multi-agent control plane and model compute plane
    accDescr: Read-only reviewers in an optional agent control plane check source control, data, leakage, mission, and capabilities. A human approval can release one immutable job specification. Kaggle or Colab executes tested training code in the separate compute plane. Models, reports, and hashes return through evaluation and human release. Agents have no direct accelerator, publication, or plant-control authority.

    subgraph CONTROL["Read-only control plane"]
        SRC["Git revision + evidence hashes"] --> REVIEW["Independent deterministic reviews"]
        REVIEW --> APPROVE{"Human approves exact revision?"}
        ADK["Optional Google ADK routing"] -.-> REVIEW
    end
    subgraph COMPUTE["Authorized compute plane"]
        JOB["Immutable job specification"] --> CODE["Tested Python training modules"]
        CODE --> ACCEL["Authorized Colab GPU or alternate Kaggle GPU"]
        ACCEL --> ART["Model + metrics + environment + hashes"]
    end
    APPROVE -->|yes| JOB
    APPROVE -->|no| HOLD["HOLD"]
    ART --> EVAL["Grouped evaluation + parity + Mac benchmark"]
    EVAL --> RELEASE{"Human release decision"}
```

**Long description:** The left control plane begins with HydroShield's Git
revision and evidence hashes. Deterministic reviewers inspect data rights,
contracts, split leakage, the mission, and role capabilities. Google ADK could
route those read-only reviews, but a human must approve the exact revision. The
approval releases an immutable job specification—not a general command shell—to
the compute plane. Tested Python modules then use an explicitly authorized
Colab GPU or the alternate Kaggle GPU. The accelerator returns a model, metrics, environment
record, and hashes. Grouped evaluation, parity, target-Mac benchmarking, and a
separate human release still follow. No agent directly publishes a model or
controls equipment.

## Google ADK boundary

Google describes ADK as supporting multi-agent composition, tools, evaluation,
and deployment. Its evaluation guidance requires assessing both final output and
the execution trajectory. Current ADK documentation also says the earlier
Sequential/Parallel/Loop template workflows have been superseded in Python 2.x
by graph and dynamic workflows. HydroShield therefore records a graph-oriented
integration specification and pins the reviewed package version instead of
embedding a rapidly changing SDK in the edge service.

For a later matched replay, report

\[
C_{trajectory}=\frac{N_{conforming\ events}}{N_{recorded\ events}}.
\]

An event conforms only when its step, candidate revision, evidence-manifest hash
and actual tools match the frozen plan. This ratio measures contract adherence,
not factual correctness. Report blocker agreement, unsupported citations,
sensitive-data exposure, latency, cost and human overrides beside it.

Use `docs/notebooks/requirements-agents.txt` in the separate model-free
replay environment. ADK 2.15.1 resolves with `google-genai==2.34.0`. A
justified live native Gemini trial uses a separate advisory environment and
its own reviewed pin. Supply `GEMINI_API_KEY` through that process environment
and select the reviewed model explicitly. The native adapter sends only the
allow-listed aggregate packet,
uses JSON-schema output, locally validates fields and evidence citations, and
supplies no function tools. The deterministic `run_pretraining_review` function
remains authoritative. Do not install either provider SDK in `backend/`, send
private raw utility data to a provider, or expose training, publication, policy
mutation, network fetch, shell, or plant-control tools.

## Notebook walkthrough

Open [`hydroshield_pretraining_multi_agent.ipynb`](notebooks/hydroshield_pretraining_multi_agent.ipynb)
and run it top to bottom from a clean local CPU kernel.

1. It records the exact external design-source revision and the optional ADK pin.
2. It loads `configs/pretraining_review.example.json` and demonstrates an honest
   `HOLD` result.
3. It prints each reviewer's actual tools and blockers.
4. It repairs a synthetic copy and demonstrates `FIXTURE_PASS`; an assertion
   proves that the fixture cannot authorize training.
5. It converts the fixture to production evidence without human approval and
   demonstrates `READY_FOR_HUMAN_APPROVAL`.
6. It constructs the safe aggregate Gemini advisory packet and reports only
   whether the environment key is present, never its value.
7. It prints the optional Google ADK integration manifest without importing,
   installing, or calling a provider. Both enable switches remain false.

The notebook is an evidence walkthrough, not the source of the review logic.
The tested implementation remains in `src/hydroshield/pretraining_review.py`.

## Source-control policy

The external course repository must not become the HydroShield Git remote. Its
domain, examples, and generated artifacts are unrelated to the water-utility
codebase. Use its revision-pinned URL as design provenance only.

HydroShield needs its own approved Git repository. A real review receipt records:

- HydroShield repository URL and commit;
- a clean worktree at review time;
- evidence-manifest SHA-256;
- candidate revision repeated in the split report and approval;
- separately versioned data, policy, model, and capability revisions.

Use the owner-selected [HydroShield repository](https://github.com/W4sP4nx2/HydroShield) and the exact reviewed revision. Source publication does not authorize training. Keep raw records, credentials, weights, authorization receipts and generated reports outside Git.

## Pain points and limitations

| Pain point | Control now present | Residual limitation |
| --- | --- | --- |
| Role labels mistaken for independent evidence | Separate findings and revision-bound outputs | Roles in one process are not organizational independence |
| Agent confidently approves bad data | Deterministic data-readiness gate owns the decision | Contract validity does not prove factual correctness |
| Train/test leakage | Explicit group, duplicate, and transform checks | Similarity leakage still needs dataset-specific inspection |
| Stale review after code change | Candidate revision must match source, split and human records | Git identity alone does not prove artifact provenance |
| Tool overreach | Actual tool allow-list plus explicit forbidden set | SDK tool configuration is not an OS sandbox |
| Notebook hidden state | Clean-kernel, top-to-bottom test and production code in `.py` | Colab/provider/runtime drift remains possible |
| More agents increase confidence theater | Fixture results cannot permit training | Live LLM reviewers remain probabilistic and correlated |
| ADK version churn | Exact optional pin and isolated environment | Pin must be deliberately upgraded and re-evaluated |
| Cost and data leakage | Offline default; no provider call or key | A live Gemini/Vertex adapter needs separate authorization |
| Structured JSON mistaken for truthful evidence | Strict local field and citation validation | Schema compliance cannot prove the model's statements are correct |
| Agents start or publish training | No such tool exists in the capability matrix | The external job launcher still needs its own enforcement |

## References

- [Managing Multi-Agent Teams, pinned design-source revision](https://github.com/W4sP4nx2/Managing-Multi-Agent-Teams/tree/04dac95f9b0d914e8a26b551b61c49de3309dea1)
- [Google ADK overview](https://developers.googleblog.com/en/agent-development-kit-easy-to-build-multi-agent-applications/)
- [Google ADK Python quickstart](https://adk.dev/get-started/python/)
- [Google ADK workflow guidance](https://adk.dev/agents/workflow-agents/)
- [Google ADK evaluation guidance](https://adk.dev/evaluate/)
- [Google ADK safety guidance](https://adk.dev/safety/)
- [Google Gen AI SDK structured-output documentation](https://googleapis.github.io/python-genai/)
- [`google-adk` 2.15.1 package release](https://pypi.org/project/google-adk/2.15.1/)
