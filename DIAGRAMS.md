# HydroShield system diagrams

**14 December 2026 · Research prototype**

Start with the [current MVP](docs/MVP_ARCHITECTURE.md), [API map](docs/ARCHITECTURE.md) or [phase review](docs/PROJECT_PHASE_REVIEW.md). The first two diagrams distinguish the running demo from the completed model study. The [local RAG flow](#from-observations-to-human-review-with-local-rag) shows where satellite and camera context can enter an authorized review. Later diagrams describe the research design and proposed release gates. Each complex figure has a short alternative and a longer description following [W3C guidance](https://www.w3.org/WAI/tutorials/images/complex/).

## One demo endpoint and two decisions

**Short alternative.** The rule qualifies one case and holds the other. A signed-in reviewer may receive a suggestion about which evidence to inspect first.

```mermaid
flowchart TD
    accTitle: HydroShield demo and evidence review
    accDescr: One POST route accepts demo or review. Demo returns the fixed queue. Review selects one synthetic case, tries an optional restricted provider choice, and returns the original rule outcome to a human even if the provider fails.
    UI["Municipal review queue"] --> API["POST /api/demo"]
    CLI["TypeScript terminal"] -->|In memory| API
    CLI -. Fixed case and explicit flag .-> SDK["Optional OpenRouter SDK"]
    SDK -. Allowed focus only .-> COPY
    API -->|demo| Q["Return both fixed cases"]
    API -->|review| ID{"Known case ID?"}
    ID -->|No| ERR["Reject invalid input"]
    ID -->|Yes| R["Load locked rule outcome"]
    R --> IN{"Signed in and key available?"}
    IN -->|Yes| OR["OpenRouter Decisions"]
    OR --> VALID{"Allowed focus for this case?"}
    VALID -->|Yes| COPY["Show approved local wording"]
    IN -->|No| FALL["Show replay focus"]
    VALID -->|Invalid or unavailable| FALL
    COPY --> VIEW["Show evidence and original status"]
    FALL --> VIEW
    VIEW --> HUMAN["Human checks next step"]
```

**Long description.** The [worker](frontend/site/worker.js) accepts `demo` to list cases and `review` with a fixed case ID. It rejects arbitrary input. The eligible case has two consecutive readings above the example threshold. The held case lacks its scheduled second observation. Each has a choice of two evidence items. The host supplies identity and the key. The external call receives fixed synthetic fields. A valid choice selects text stored in the worker. Otherwise the reviewer sees a labeled fallback. No local records, camera inputs or policy documents enter the provider request. The [terminal](frontend/terminal/README.md) runs the same handler locally without a hosted identity. Its separate `--advise` option allows only a synthetic focus choice through the SDK. The diagram ends at review because the worker cannot approve or dispatch a referral.

## Satellite experiment and camera training

**Short alternative.** The satellite experiment failed its comparison. The camera experiment awaits human review of potential duplicates. Both remain outside serving.

```mermaid
flowchart TB
    accTitle: Independent satellite and camera evidence
    accDescr: The satellite study trained on India and Pakistan, selected checkpoints on Paraguay and tested once on a US event. MNDWI beat LoRA on both measures. The camera reference was measured on an Alpine lake. MaSTr1325 training separately awaits duplicate review and authorization.
    subgraph Sat["Satellite study completed"]
        direction TB
        P["232 paired chips"] --> G["217 meet coverage rule"]
        G --> T["Train on 85 chips in India and Pakistan"]
        T --> V["Select on 65 Paraguay chips"]
        V --> LOCK["Freeze models and controls"]
        LOCK --> U["Test on 67 US chips"]
        U --> R{"Beat controls on IoU and boundary F1?"}
        R -->|No| HOLD["Keep LoRA offline"]
        HOLD --> N["Reserve new events for infrared study"]
    end
    subgraph Camera["Independent camera work"]
        direction TB
        F["Published SegFormer-B0"] --> X["Score 2,096 Swiss lake frames"]
        X --> B["Report water misses and false positives"]
        M["1,325 marine image pairs"] --> D["22 groups await human review"]
        D -. If accepted .-> S["Refreeze groups and authorize one run"]
        S -. Future .-> O["Ten-image learning check"]
    end
```

**Long description.** The [satellite study](docs/SATELLITE_EVALUATION.md) excluded 15 low-coverage pairs, then kept entire events in a single split. MNDWI reached 76.54% water IoU and 83.62% mean boundary F1. The LoRA model reached 17.14% and 10.23%. The team keeps that US event out of tuning. The [camera study](docs/BASELINE.md) counted liquid water against ice and snow. A separate marine dataset needs duplicate decisions, accepted splits and an authorized run. A successful learning check would establish that fitting works. It would leave site performance and field benefit open.

The remaining figures cover local retrieval, optional workflow tools, public research and the proposed pilot. A dashed relationship indicates an optional or future step where labeled.

## From observations to human review with local RAG

**Short alternative.** Satellite and camera observations give context to a
sensor or laboratory finding. Local Qdrant retrieves relevant procedures.
A human reviews the evidence with or without a cited summary from Ollama.

**Status.** The [local research replay](docs/LOCAL_REPLAY.md) now connects
public USGS readings, a ROSEBUD camera frame and Copernicus Sentinel-2
coverage to the Python case engine, embedded Qdrant, loopback Ollama and a
human review page. These are separate examples on a simulated clock.
Only the sensor triggers this replay. The diagram also shows the broader
utility design, which requires separate authorisation. The case API itself
does not automatically invoke retrieval-augmented generation (RAG).

```mermaid
flowchart TB
    accTitle: HydroShield observations, local policy retrieval and human review
    accDescr: A water-quality case needs a valid sensor trigger or an approved abnormal lab finding. Satellite and camera data provide context. A separate index of approved procedures feeds local Qdrant. Scope filters precede ranking. A human reviews eligible excerpts or a validated summary from local Ollama. Failed checks go to manual review without generated advice.

    SAT["Satellite<br/>Sentinel-1/2 · GPM IMERG"] --> CLIMATE["Check dates and coverage<br/>Radar · NDWI · rainfall"]
    CAM["Camera<br/>Signed RGB frames"] --> VISION["ONNX segmentation<br/>Water fraction · waterline"]
    SENSOR["Sensors<br/>IoT · SCADA · CSV"] --> RULE["Check times and units<br/>Apply approved site rules"]

    CLIMATE -->|Context| CASE["Local case evaluation<br/>FastAPI · Python rules"]
    VISION -->|Context| CASE
    RULE -->|Site rule result| CASE
    LAB["Approved abnormal<br/>lab finding"] -->|Trigger| CASE

    CASE -->|Eligible case| SCOPE["Release and basin<br/>Jurisdiction and case date"]
    SOP["Approved procedures<br/>Verify revision and hash"] --> EMBED["Split and embed locally<br/>MiniLM in replay"]
    SCOPE -->|Query| Q["Local Qdrant<br/>Filter by scope<br/>Rank by cosine similarity"]
    EMBED -->|Policy index| Q
    Q --> CHECK["Verify sources<br/>and eligible excerpts"]

    CHECK -->|Cited excerpts| REVIEW["Human review<br/>Inspect sources and decide"]
    CHECK -.->|Optional after checks| OLLAMA["Local Ollama · loopback<br/>Draft a cited summary"]
    OLLAMA --> VERIFY["Validate citations<br/>and permitted actions"]
    VERIFY -->|Valid summary| REVIEW
    CASE -->|Ineligible case| MANUAL["Withhold summary<br/>Flag the reason"]
    CHECK -->|No eligible evidence| MANUAL
    VERIFY -->|Failed or unavailable| MANUAL
    MANUAL --> REVIEW

    classDef input fill:#E4F3F8,stroke:#30647B,color:#16273B
    classDef local fill:#E1F3EC,stroke:#3D735D,color:#163E35
    classDef optional fill:#EEEAF9,stroke:#6F5E9D,color:#382854
    classDef hold fill:#F9E4DF,stroke:#9B4837,color:#54271E
    classDef human fill:#F9E9CB,stroke:#815920,color:#493013,stroke-width:2px
    class SAT,CAM,SENSOR,LAB,SOP input
    class CLIMATE,VISION,RULE,CASE,SCOPE,EMBED,Q,CHECK local
    class OLLAMA,VERIFY optional
    class MANUAL hold
    class REVIEW human
```

### Long description of the local workflow

1. **Check each source separately.** Preserve acquisition dates and coverage
   for Sentinel-1 radar, Sentinel-2 water indices and GPM rainfall. An approved
   camera model can estimate visible water extent and the waterline. Validate
   sensor readings against the station, units, time window and quality rules.
   CSV files can supply those readings.
2. **Decide whether a case qualifies.** For water quality, the
   [case engine](src/hydroshield/case_engine.py) requires a sensor reading that
   triggers a site rule or an approved abnormal lab finding. Imagery alone
   cannot establish contamination. If the case is eligible, the caller can
   request [a separate evidence search](backend/app/api/evidence.py).
3. **Retrieve local policy.** Index approved standard operating procedures
   (SOPs) separately from raw observations. The offline replay uses cached
   MiniLM to encode both the passages and the question. The default service
   uses FastEmbed. [Qdrant](backend/app/rag/qdrant_store.py) restricts the search to released policy IDs, basin, jurisdiction and
   effective dates before ranking. Keep source IDs and revisions with each
   excerpt. No match means manual review, never a broader search.
4. **Keep generation optional.** The [vision analysis route](backend/app/api/vision.py)
   also checks camera confidence and similar scoped incidents before calling
   [Ollama](backend/app/rag/ollama_synthesizer.py) on loopback. Local
   generation is off by default. The [audit gate](backend/app/rag/grounding_gate.py)
   rejects unsupported citations or actions. If generation fails, the reviewer
   can still inspect eligible evidence and follow the manual procedure.
5. **Leave the decision with a person.** A qualified reviewer checks the
   original evidence, missing data and cited procedures before deciding
   whether to investigate or escalate. The service issues no plant commands.

### Optional review tools

**Short alternative.** Direct Python provides the reference checks. LangChain,
LangGraph and Google ADK are separate research options. Only an explicitly
approved aggregate may reach Gemini through the Google Gen AI SDK.

```mermaid
flowchart TB
    accTitle: Optional HydroShield review tools outside the local service
    accDescr: Offline comparisons wrap the Python workflow with LangChain or run the same six checks in LangGraph or Google ADK. A separate optional Gemini critic receives approved aggregates only. It may add a hold or escalation. A human retains release authority.

    BASE["Direct Python checks<br/>Fixed evidence and code"] -.-> LC["LangChain Core<br/>Python workflow wrapper"]
    BASE -.-> LG["LangGraph<br/>Six fixed reviewers"]
    BASE -.-> ADK["Google ADK<br/>Six model-free reviewers"]
    LC --> COMPARE["Compare with Python<br/>Preserve all blockers"]
    LG --> COMPARE
    ADK --> COMPARE
    BASE -->|Reference| COMPARE
    BASE -.-> SAFE["Approved aggregate only<br/>Separate opt-in"]
    SAFE -.-> SDK["Google Gen AI SDK<br/>Gemini cloud · no tools"]
    COMPARE --> OWNER["Human release review<br/>Exact revision only"]
    SDK -.->|May add HOLD or ESCALATE| OWNER

    classDef local fill:#E1F3EC,stroke:#3D735D,color:#163E35
    classDef optional fill:#EEEAF9,stroke:#6F5E9D,color:#382854
    classDef human fill:#F9E9CB,stroke:#815920,color:#493013,stroke-width:2px
    class BASE,COMPARE local
    class LC,LG,ADK,SAFE,SDK optional
    class OWNER human
```

**Long description.** None of these tools is required for local retrieval or
case review. [LangChain Core](src/hydroshield/agents/langchain.py) wraps the
existing Python workflow. [LangGraph](src/hydroshield/agents/graph.py) and
[Google ADK](src/hydroshield/agents/adk.py) run the same six deterministic
checks for comparison. The optional [Gemini critic](src/hydroshield/agents/advisory.py)
receives only approved aggregate results. Raw imagery, telemetry and policy
text stay local. Gemini cannot clear a blocker or approve a release.

[Local RAG integration](docs/NATIVE_RAG_INTEGRATION.md) ·
[Provider and approval rules](docs/ADR-013-ADVISORY-PROVIDERS-AND-TRAINING-GATES.md)

## Current workflow, synthetic intake and provider boundaries

**Short alternative.** Public satellite coverage, synthetic agent review,
controlled camera training and cited policy retrieval run in separate lanes.

```mermaid
flowchart TD
    accTitle: HydroShield pipeline and decision gates
    accDescr: The synthetic IoT lane validates an expected schedule and observations, computes evidence receipts and compares six deterministic reviewer decisions in direct Python and fixed LangGraph. The replay can produce a fixture pass or hold and always disables training. Separate lanes cover public satellite provenance, human-gated camera training and scoped policy retrieval. Only a fixed synthetic example enters the OpenRouter trial.

    subgraph REPLAY["Local synthetic IoT replay"]
        direction TB
        I["Expected schedule and fixture observations"] --> IP["Validate normalized input with Pydantic"]
        IP -->|Invalid input| IR["Reject malformed packet"]
        IP -->|Valid input| ID["Derive quality, group leakage and shift receipts"]
        ID --> IA["Six existing reviewers<br/>Direct Python and matched fixed LangGraph"]
        IA --> IO["FIXTURE_PASS or HOLD<br/>training_permitted = false"]
    end

    subgraph SAT["Public satellite evidence"]
        direction TB
        S1["Sentinel-1 / Sentinel-2 + native-grid IMERG"] --> S2["Validate provenance, timing, masks and coverage"]
        S2 --> S3["Read-only coverage and index receipts"]
    end

    subgraph TRAIN["Controlled Colab camera experiment"]
        direction TB
        D["1,325 MaSTr1325 RGB / mask pairs"] --> R["Human review of 22 groups and refrozen bundle"]
        R --> H{"Verify exact input hashes<br/>and human authorization"}
        H -->|Pass| C["CUDA smoke and ten-image overfit<br/>Finite nonzero gradients and water IoU ≥ 0.95"]
        C --> T["Train and select on calibration Boundary F1"]
        T --> E["Verify ONNX parity and lock artifact digests"]
        E --> L["One locked test attempt and device benchmark"]
        H -->|Blocked| X["Record HOLD and reasons"]
        C -->|Failed| X
        T -->|Failed| X
        E -->|Failed| X
        L -->|Failed or release denied| X
        L -->|Separate human release review| V["Read-only model evidence"]
        G["Optional Gemini API critic<br/>Aggregate evidence and no tools"] -.->|May add HOLD or ESCALATE| H
    end

    subgraph RETRIEVAL["Scoped policy retrieval"]
        direction TB
        Q["Approved policy scope → local Qdrant → cited evidence"] --> QR["Read-only cited evidence"]
        F["Fixed synthetic example"] -.-> O["Optional OpenRouter formatting trial"]
        O -.-> XOUT["Validate trial output separately"]
    end

    classDef data fill:#E4F3F8,stroke:#30647B,color:#16273B
    classDef gate fill:#F9E9CB,stroke:#815920,color:#16273B
    classDef optional fill:#EEEAF9,stroke:#6F5E9D,color:#16273B
    classDef hold fill:#F9E4DF,stroke:#9B4837,color:#16273B
    classDef evidence fill:#E1F3EC,stroke:#3D735D,color:#16273B
    class I,IP,ID,IA,S1,S2,D,C,T,E,L,Q data
    class R,H gate
    class G,F,O,XOUT optional
    class IR,X hold
    class IO,S3,V,QR evidence
```

**Long description.** The synthetic IoT lane freezes the expected schedule
and validates observed fixture readings. Typed receipts drive the same six
deterministic reviewers in direct Python and fixed LangGraph. A hold or
fixture pass keeps training disabled. Public Sentinel and native-cell IMERG
observations retain coverage and their own dates. The controlled MaSTr1325
run requires the 22-group human decision, refreeze and live CUDA input
verification. Verification and a locked test follow calibration selection.
Gemini may add a review interruption from aggregate evidence. The OpenRouter
trial uses a fixed synthetic example. The separate local presentation cache
reruns scope and citation checks on hits.
[Data handoff and replay](docs/SYNTHETIC_DATA_REPLAY.md) ·
[MVP architecture](docs/MVP_ARCHITECTURE.md) ·
[Provider and gate decision](docs/ADR-013-ADVISORY-PROVIDERS-AND-TRAINING-GATES.md).

## Public observation formatter experiment

**Short alternative.** The Python runner trains on one frozen split and compares
base and adapter outputs on a separate set of observations.

```mermaid
flowchart LR
    accTitle: HydroShield public observation formatter
    accDescr: Public observations from NASA IMERG, Brisbane Colmslie and NOAA GLSEA enter source checks and a fixed grouped split. Only train observations enter local TRL supervised fine-tuning. The runner compares base and reloaded adapter responses on the same held-out rows and saves predictions and JSON metrics for the notebook and dashboard.

    S["Public source observations"] --> P["Verify sources and freeze groups"]
    P --> T["66 training rows"]
    P --> H["40 held-out rows"]
    B["Pinned SmolLM2 base"] --> L["TRL SFT with LoRA and 512-token cap"]
    T --> L
    L --> A["Save and reload adapter"]
    A --> E["Compare base and adapter"]
    B --> E
    H --> E
    E --> R["Save metrics and predictions"]
    R --> N["Notebook and dashboard"]
```

**Long description.** Source hashes and group rules define the two inputs to the
experiment. The train partition updates a rank-8 adapter on the pinned base.
The evaluator uses identical held-out rows and decoding settings for the base
and reloaded adapter. The notebook reads the saved outputs. See the
[readme setup](docs/RESEARCH_GUIDE.md#public-observation-formatter) for the Python entry point,
hardware, and file locations.

## Figure H1. High-level technical execution

**Short alternative:** An authorised dataset passes inventory, contract,
canonicalisation, rule-or-model, evaluation and signed-release gates before a
read-only case reaches a qualified operator. A failure stops the path.

```mermaid
flowchart LR
    accTitle: HydroShield high-level technical execution
    accDescr: Written authority and an immutable dataset inventory enter source-specific validation and quarantine. Accepted records become canonical evidence. The smallest justified rule or model is evaluated on grouped evidence and the target runtime. A human-approved signed release is required before the local service can assemble a read-only case. A qualified operator owns acknowledgement and action. Data and model indicators remain separate from operator outcomes.

    A["1 Permission + file list"] --> B["2 Check every record"]
    B --> C["3 Clean, standard data"]
    C --> D["4 Rule or small model"]
    D --> E["5 Test accuracy, speed and memory"]
    E --> F{"6 Release approved?"}
    F -->|No| H["HOLD / repair"]
    F -->|Yes| G["7 Create read-only case"]
    G --> O["8 Operator reviews and decides"]
```

**Long description.** Written authority, source terms, hashes, dictionaries and
dependency groups define the input. Records that fail scope, timestamp, unit,
method or quality checks are quarantined. Accepted evidence is canonicalised
without inventing semantics. A transparent rule is preferred; a model is added
only when target evidence and ablation justify it. Grouped evaluation,
calibration, parity, latency and memory precede a signed human release. The
runtime validates that release before presenting a scoped case. The operator,
not the model, owns acknowledgement, sampling, inspection or escalation. See
[ADR-008](docs/ADR-008-HIGH-LEVEL-TECHNICAL-EXECUTION.md).

## Figure H2. Climate-action measurement and claim gate

**Short alternative:** Climate context and a valid utility trigger enter a
future authorised study with a frozen baseline. Human response and adjudicated
outcomes produce two indicators; only a valid comparison can support a bounded
adaptation claim.

```mermaid
flowchart LR
    accTitle: HydroShield climate-action measurement and claim gate
    accDescr: A heavy-rainfall or flood-related period supplies context, while a site-approved utility rule supplies the trigger. Before a shadow study, the team freezes a comparable baseline, event and station-day denominators, acknowledgement and workload definitions. A read-only case reaches a qualified operator. Authenticated acknowledgements, dispositions, false reviews, missed events and missing acknowledgements are retained. Baseline comparison reports acknowledgement time and false reviews per eligible station-day. Missing authority, denominator or attribution prevents a climate-benefit claim.

    H["1 Flood or drought context"] --> T["2 Valid plant signal"]
    T --> B["3 Record the earlier period"]
    B --> C["4 Show read-only case"]
    C --> R["5 Operator responds"]
    R --> O["6 Review the result"]
    O --> G{"7 Does the comparison support the claim?"}
    G -->|No| S["Narrow, pivot or stop"]
    G -->|Yes| P["Bounded adaptation result"]
```

**Long description.** Public GPM and Sentinel observations establish
availability-aware hazard context but cannot open a water-quality case. A valid,
site-approved utility trigger is required. Before results are observed, the
study freezes a comparable baseline, eligible events, station-days, onset,
acknowledgement and review definitions. A read-only case supports qualified
human review. The study retains false reviews, misses and missing
acknowledgements. It then reports median and p90 acknowledgement time, coverage
and false reviews per eligible station-day. Without written authority,
valid denominators and case-linked changed action, the current claim remains
no demonstrated climate benefit. See
[ADR-009](docs/ADR-009-CLIMATE-ACTION-MEASUREMENT.md).

## Figure H3. Current research and future operator path

**Short alternative:** HydroShield currently turns traceable public satellite
evidence into an executive research decision. A separately authorised future
study may compare matched operator reviews; the two systems do not share data by
default.

```mermaid
flowchart LR
    accTitle: Current HydroShield research path and separate future operator path
    accDescr: The current path has 48 half-hour observations for a native NASA GPM IMERG cell, one Copernicus Sentinel-1 RTC item and one Sentinel-2 Level-2A item. Time, quality and provenance checks create a provisional evidence-coverage count and missing-layer list. Independent acceptance remains blocked until the event-layer protocol and review rules are frozen. An executive may stop, continue, fund validation or request independent review. A separate dotted path begins only after a real entity authorises users, records, security and study rules. No public dashboard record becomes an operational instruction.

    subgraph NOW["Current public research system"]
        PUBLIC["Current public inputs<br/>1 GPM native cell, 48 half-hours<br/>1 S1 RTC + 1 S2 L2A item"] --> CHECK["Offline time, quality,<br/>equation + provenance checks"]
        CHECK --> COVERAGE["Provisional coverage<br/>3 layers observed on separate dates<br/>event acceptance pending"]
        COVERAGE --> EXEC["Executive research decision"]
    end

    EXEC --> STOP["Stop or revise"]
    EXEC --> CONTINUE["Continue or fund validation"]
    EXEC --> INDEPENDENT["Request independent review"]

    CONTINUE -. "new authority, users and data design" .-> AUTH{"Real entity authorises<br/>a separate study?"}
    subgraph LATER["Future restricted study"]
        AUTH -->|No| HOLD["HOLD"]
        AUTH -->|Yes| CASES["Frozen matched incidents"]
        CASES --> CURRENT["Current workflow"]
        CASES --> HS["HydroShield evidence view"]
        CURRENT --> METRICS["Acknowledgement minutes<br/>false reviews / eligible station-day"]
        HS --> METRICS
    end
```

**Long description.** The public Itajaí/Blumenau package contains one native
0.1° GPM IMERG cell with 48/48 half-hours and 1.675 mm on 2023-09-09 UTC, one
processed Sentinel-1 RTC item and one processed Sentinel-2 L2A item. The
acquisition dates describe separate observations. The pipeline records hashes,
quality and equations. The event-layer protocol and independent acceptance
remain pending. The report lists every missing layer. The
executive can stop, revise, continue, fund validation or request independent
review. None is a flood warning or treatment decision. The future path starts
at a new authorization gate. Only a real
entity can approve participants, operational records, security, retention and
stop rules. Matched incidents may then be reviewed under both conditions. The
study reports complete acknowledgement and false-review denominators; no
current time-saving or climate-impact result is inferred.

## Figure H4. Optional agent review control plane

**Short alternative:** A fixed LangGraph sends one revision-bound packet to six
deterministic reviewers, validates their typed receipts, joins them in a
fail-closed reducer and pauses for exact-revision human approval. An optional
no-tools Gemini critic may only add a hold or escalation.

```mermaid
flowchart LR
    accTitle: Optional HydroShield agent review control plane
    accDescr: One candidate revision and one evidence-manifest hash enter a fixed no-model LangGraph. Six parallel nodes run the same deterministic source-control, data, equation, leakage, mission and capability functions as direct Python. Each returns a strict Pydantic receipt. The reducer rejects missing, duplicate or divergent receipts and produces HOLD when any hard check fails. Passing production evidence pauses at a human approval interrupt bound to the exact revision. Optional no-tools Gemini may add HOLD, ESCALATE or NO NEW BLOCKER but cannot remove a blocker or approve. A hash-verified immutable run receipt is exposed through read-only FastAPI routes. The graph has no training, publication or plant-control tool.

    REV["Candidate revision +<br/>evidence-manifest hash"] --> GRAPH["Fixed LangGraph<br/>no model · no tools"]
    GRAPH --> RULES["Parallel deterministic nodes<br/>source · data · equations<br/>leakage · mission · capabilities"]
    RULES --> RECEIPTS["Strict Pydantic receipts"]
    RECEIPTS --> REDUCER["Fail-closed reducer<br/>complete · unique · baseline-matched"]
    REDUCER --> PASS{"All hard checks pass?"}
    PASS -->|No| HOLD["HOLD"]
    PASS -->|Yes| PACKET["Aggregate safe receipt"]
    PACKET -. "optional, no tools" .-> GEMINI["Gemini critic<br/>HOLD · ESCALATE · NO NEW BLOCKER"]
    REDUCER --> TRACE["Trajectory check<br/>steps · revision · tools"]
    GEMINI --> TRACE
    TRACE --> OK{"No new blocker and<br/>trajectory conforms?"}
    OK -->|No| HOLD
    OK -->|Yes| HUMAN{"Named human approves<br/>the exact revision?"}
    HUMAN -->|No| WAIT["Wait or repair"]
    HUMAN -->|Yes| JOB["One bounded training job"]
    HOLD --> RUN["Immutable run receipt"]
    WAIT --> RUN
    JOB --> RUN
    RUN --> API["Read-only FastAPI<br/>GET research runs"]
```

**Long description.** The workflow begins with an immutable candidate and
evidence manifest. Deterministic functions check source control, data
readiness, equation receipts, split leakage, the training mission and the
actual capability matrix. Graph nodes call the same functions as the direct
baseline, and the reducer rejects incomplete, duplicate or divergent receipts.
They remain authoritative. An optional Gemini call
receives aggregate fields only and has no tools. Its allowed output cannot
approve anything. The trajectory evaluator verifies that required steps were
completed against the same revision and that every used tool appears in the
role allow-list. A failure adds a hold. A named human may approve only the exact
candidate and bounded action. Each dry run is hashed and written once; FastAPI
may read but cannot create it. The public dashboard and plant systems remain
outside this control plane. See the
[agentic strategy](docs/strategy/NORTH_STAR_AND_AGENTIC_STRATEGY.md).

## Figure H5. Practical executive-agent loop

**Short alternative:** A frozen aggregate receipt is observed before any action
is proposed. Deterministic checks set a safety floor, an optional no-tools model
proposes one governance action, validators accept or reject it, and the system
records a dry-run result for human review without changing external state.

```mermaid
flowchart LR
    accTitle: Practical HydroShield executive-agent research loop
    accDescr: A research question points to one frozen executive evidence receipt. The sandbox observes its event-spec revision, evidence-manifest hash, evidence-coverage numerator and denominator, missing layers, assumptions and claim limits. Deterministic checks set the minimum governance action. An optional no-tools model proposes one action and cites supplied evidence identifiers. Schema, citation, product-claim and safety-floor checks either record the proposal or fall back to the deterministic action. A human reviews the dry-run receipt. The loop stops without changing an external system.

    P["Research question"] --> O["Observe frozen evidence<br/>revision · counts · gaps · limits"]
    O --> D["Deterministic checks<br/>set minimum action"]
    D --> A["Optional model proposes<br/>one action + citations"]
    A --> V{"Valid schema, citations,<br/>claims and safety level?"}
    V -->|No| F["Use deterministic fallback"]
    V -->|Yes| R["Accept proposal"]
    F --> L["Write dry-run trace"]
    R --> L
    L --> H["Human reviews"]
    H --> S["Stop<br/>external state unchanged"]
```

**Long description.** The prompt names a research question; it is not an
instruction to act. The sandbox first reads an immutable aggregate receipt and
checks its revision, evidence counts, missing layers, assumptions and claim
ceiling. Exact rules choose the least permissive action allowed. Gemini or
Ollama may then propose stop, continue research, fund validation or request
independent review. The model has no tools. Its short rationale and evidence
IDs are checked. A weaker action, invented citation, unsupported product claim
or private-reasoning tag is rejected. The final record is a dry run for a human.

## Figure H6. Feasibility boundary

**Short alternative:** The current Mac can validate aggregate receipts, run
deterministic rules, call an optional small local or remote model and write a
dry-run report. Co-temporal GPM coverage, independent layer review, multiple cases and
approved adjudication are still required before a benchmark claim; utility and
plant actions remain outside the system.

```mermaid
flowchart TB
    accTitle: Feasible now, blocked benchmark and excluded operational scope
    accDescr: The feasible current zone contains one controlled aggregate Sentinel receipt, deterministic governance code, optional no-tools Gemini and local Ollama comparison, validation and a dry-run JSON receipt on the eight-gigabyte Mac. The evidence-needed zone contains co-temporal GPM coverage, independent layer review, multiple frozen event packages and an approved independent adjudication protocol. Only after those items exist can the three-arm comparison report performance. A separate excluded zone contains utility records, alerts, treatment recommendations, publication authority and plant control.

    subgraph NOW["Feasible now · offline research"]
        E["Aggregate Sentinel and IMERG receipt"] --> R["Rules + schema checks"]
        R --> M["Optional Gemini / local Ollama<br/>no tools"]
        M --> J["Dry-run JSON receipt"]
    end

    subgraph NEED["Required before benchmark claims"]
        G["Co-temporal weather coverage"]
        I["Independent layer review"]
        C["Multiple frozen cases"]
        A["Approved adjudication protocol"]
    end

    J -. "walkthrough only" .-> NEED
    G --> B["Three-arm benchmark"]
    I --> B
    C --> B
    A --> B

    subgraph OUT["Outside this system"]
        U["Utility / laboratory / SCADA records"]
        W["Warnings or treatment advice"]
        P["Publication or plant control"]
    end
```

**Long description.** The executable research path fits the local machine
because it processes aggregate JSON rather than imagery or training tensors.
The local model is optional and unloads independently; Gemini is an optional
comparison call. The current single receipt can demonstrate control flow and
failure handling only. A scored study needs co-temporal weather coverage, independently reviewed
Sentinel and GPM evidence, several frozen cases and a hidden adjudication ledger.
Operational records and actions require a different authorised architecture.

## Figure H7. Three-arm benchmark design

**Short alternative:** One frozen executive case set is copied unchanged to
deterministic, Gemini and Ollama arms. All outputs pass the same validator and
are compared with a hidden independent ledger. Scoring remains blocked while
the benchmark protocol is draft.

```mermaid
flowchart LR
    accTitle: HydroShield three-arm executive-agent benchmark
    accDescr: A frozen set of executive evidence cases is separated from a hidden independent adjudication ledger. Identical safe case packets enter deterministic rules, rules plus Gemini and rules plus local Ollama. None of the model arms has tools. Every output passes the same action, citation, claim and revision validator. Once the case-count rule, action-class coverage and adjudication method are approved, results are compared with the hidden ledger using exact agreement, macro F1, citation validity, unsupported claims, trajectory conformance, human overrides, latency, tokens and cost. Until approval, only a walkthrough receipt is allowed.

    CASES["Frozen executive cases<br/>same packets for every arm"] --> RULES["Rules only"]
    CASES --> GEM["Rules + Gemini<br/>no tools"]
    CASES --> OLL["Rules + Ollama<br/>no tools"]
    RULES --> V["Shared validator"]
    GEM --> V
    OLL --> V
    LEDGER["Hidden independent<br/>adjudication ledger"] --> SCORE
    V --> READY{"Protocol approved?"}
    READY -->|No| WALK["Walkthrough only<br/>no performance claim"]
    READY -->|Yes| SCORE["Counts + metrics<br/>no threshold invented"]
```

**Long description.** The study prevents input drift by sending the same
aggregate packets to every arm. Reference decisions are kept in a separate
ledger so the models cannot see them. The shared validator applies the same
revision, action, citation and claim rules to all outputs. An approved protocol
must define how many cases are needed, how the four actions are represented and
how reviewer conflicts are resolved. The report retains numerators and
denominators and does not convert agent agreement into operational or climate
benefit.

## Figure A. Narrow MVP decision checkpoints

See the [current delivery and workshop view](docs/strategy/HYDROSHIELD_JOURNEY.md#innovation-flow-and-delivery-order)
for the satellite receipt, operator workflow, and parallel model gates.

**Short alternative:** HydroShield must first confirm a real operator problem,
then demonstrate demand and technical readiness, and only then combine an
authorized baseline and shadow study into a bounded case for change.

```mermaid
flowchart TD
    accTitle: HydroShield narrow MVP decision checkpoints
    accDescr: The first stage defines one user, one heavy-rainfall or flood-related event, one treatment-site intake and one raw-water turbidity signal, then asks whether evidence shows a real measurable problem. The second stage compares the operator, buyer, data owner and security gatekeeper while completing a reproducible public benchmark and deterministic case replay, then asks whether one segment has serious demand and a credible adoption path. The third stage combines problem, technical, outcome, climate-relevance and economic evidence, then asks whether a bounded claim and next investment are justified. Weak evidence returns to revision; missing field evidence keeps the impact claim Expected; contradictory evidence narrows, redesigns or stops the use case.

    SCOPE["Narrow scope<br/>One site · one flood-related event · one turbidity signal"]

    subgraph DEFINE["1 · DEFINE THE OPPORTUNITY"]
        D1["Name the user<br/>Duty operator or water-quality analyst"]
        D2["Map current work<br/>Notice → check → corroborate → acknowledge"]
        D3["Document the possible problem<br/>Delay, duplicate checks, missing evidence or weak audit trail"]
        G1{"Checkpoint 1<br/>Real, important and measurable problem?"}
        D1 --> D2 --> D3 --> G1
    end

    subgraph DEMAND["2 · INVESTIGATE DEMAND"]
        I1["Compare segments<br/>User · buyer · data owner · IT/OT gatekeeper"]
        I2["Rehearse the method<br/>Public benchmark + deterministic read-only case replay"]
        I3["Test willingness to change<br/>Only after the public-readiness gate"]
        G2{"Checkpoint 2<br/>Serious demand, authority and adoption path?"}
        I1 --> I2 --> I3 --> G2
    end

    subgraph CASE["3 · MAKE THE CASE"]
        M1["Problem evidence<br/>Authorized workflow observation"]
        M2["Technical evidence<br/>Provenance, reproducibility, security and availability"]
        M3["Outcome evidence<br/>90-day baseline + read-only shadow study"]
        M4["Decision evidence<br/>Time, coverage, false reviews, cost and limitations"]
        G3{"Checkpoint 3<br/>Bounded claim and next investment justified?"}
        M1 --> M2 --> M3 --> M4 --> G3
    end

    SCOPE --> D1
    G1 -- "Yes" --> I1
    G1 -- "Weak / no" --> R1["Revise the user, event or problem<br/>or stop this use case"]
    G2 -- "Yes" --> M1
    G2 -- "Technical gap" --> R2["Repair benchmark or replay"] --> I2
    G2 -- "No demand" --> R3["Stop or select another customer problem"]
    G3 -- "Complete evidence" --> GO["Proceed to bounded pilot conclusion or next investment"]
    G3 -- "Field evidence missing" --> EXPECTED["Keep claim Expected<br/>No operator-time or climate-impact claim"]
    G3 -- "Contradictory" --> R4["Narrow, redesign or stop"]

    F["Foresight scenarios<br/>Heavier rainfall · sensor failure · missing satellite · connectivity loss · policy change"]
    F -. "creates failure tests and stop rules" .-> D3
    F -. "tests whether demand survives future conditions" .-> I3
    F -. "defines limitations and robust choices" .-> M2
```

### Long description

**Define the opportunity.** We begin with one future authorized treatment site,
one heavy-rainfall or flood-related period, one raw-water turbidity signal and
one duty-operator workflow. We map how the operator notices, checks,
corroborates and acknowledges the signal. Checkpoint 1 asks whether authorized
evidence supports a real, important and measurable problem. If not, we revise
or stop rather than add more technology.

**Investigate demand.** We separate the daily user, budget owner, data owner and
IT/OT security gatekeeper. Before external target-data work, the public
benchmark and deterministic case replay must be reproducible. Checkpoint 2 asks
whether one segment has a serious problem, decision authority and a credible
adoption path. Technical failure returns to the replay; absent demand stops the
use case.

**Make the case.** Problem observations, technical receipts, an authorized
90-day baseline, a read-only shadow study, costs and limitations form distinct
evidence classes. Checkpoint 3 permits a bounded claim only when the full chain
exists. Missing field evidence keeps the claim Expected; contradictory results
require narrowing, redesign or stopping. Foresight scenarios become failure
tests and stop rules, not predictions or impact evidence.

## Figure B. Theory of change, risky connections and learning loop

**Short alternative:** We first prove that the public method and deterministic
replay are reproducible. After that gate, future authorized records must form a
trustworthy case, and the case must improve qualified acknowledgement without
unsafe workload; failure opens a repair, pivot or stop decision.

```mermaid
flowchart TD
    accTitle: HydroShield theory of change with two riskiest connections
    accDescr: Public data and fixtures first rehearse the method and must pass an independent readiness review. Only then may a bounded authorization request provide target records. Risk A is the connection from authorized and semantically aligned records to a trustworthy traceable case. Risk B is the connection from a traceable case to faster qualified acknowledgement without excessive false reviews, missed cases or confusion. Failed evidence alignment returns to source repair or stops intake. Failed operator value removes the time-saving proposition and may pivot the reusable work to an evidence-provenance and data-readiness audit toolkit. Human review records what was observed, interprets it separately and starts a new revision; finance remains external context rather than a runtime component.

    P["Public benchmark + deterministic replay<br/>Reproducibility · provenance · failure paths"]
    G{"Public-readiness gate<br/>Independent review passes?"}
    H["Future bounded authorization<br/>One site · one period · one turbidity rule"]
    D["Authorized records<br/>Units · clocks · methods · revisions · outcomes"]
    C["Traceable read-only case<br/>Evidence, uncertainty and missingness visible"]
    O["Qualified operator review<br/>Acknowledgement + disposition"]
    E["Bounded outcome evidence<br/>Time · coverage · review burden · misses"]
    L["Learning decision<br/>Continue · narrow · pivot · stop"]

    P --> G
    G -- "No" --> R1["Repair benchmark or replay<br/>No outreach or impact claim"]
    G -- "Yes" --> H --> D
    D -- "Risk A: can records form a trustworthy case?" --> C
    D -- "No: authority or meaning fails" --> R2["Quarantine, repair or stop intake"]
    C -- "Risk B: does the case improve qualified acknowledgement safely?" --> O --> E --> L
    L -- "Continue with a human-approved revision" --> N["New revision starts again<br/>at public benchmark + deterministic replay"]
    L -- "No operator-time value" --> V["Remove time-saving claim<br/>Test evidence-audit toolkit opportunity"]

    A["People and realities<br/>Operator · quality · data · security · research · community"]
    A -. "sets needs, permissions and stop rules" .-> H
    A -. "adjudicates value and burden" .-> E
    F["Patient validation support<br/>Context only; not an MVP feature"]
    F -. "may support later independent validation" .-> L
```

### Long description

**Current evidence path.** We begin with a reproducible public benchmark and a
deterministic replay containing normal and failure cases. An independent review
must confirm provenance, leakage control, reproducibility and fail-closed
behavior. Failure returns to technical repair; it does not trigger utility
outreach or an impact claim.

**Risk A — evidence feasibility.** After public readiness, a bounded written
authorization may permit one site's records. Units, clocks, methods, revisions,
quality and outcomes must align without semantic invention. If authority or
meaning fails, we quarantine, repair or stop the source rather than impute a
decision-critical meaning.

**Risk B — operator value.** A traceable case must then help a qualified
operator acknowledge and disposition the signal without excessive false
reviews, missed cases or confusion. We test this only in an authorized study
with a frozen baseline, independent eligible station-days and retained missing
acknowledgements. A technically correct case is not evidence of user benefit.

**Learning and opportunity.** Human review records observations separately
from interpretations and chooses to continue, narrow, pivot or stop. If the
case does not improve acknowledgement, we remove the time-saving claim and test
whether the reusable contracts and receipts solve an evidence-provenance and
data-readiness audit problem instead. Patient validation support is external
context, not a software component or assumed business model. Ally roles and the
learning-log template are maintained in the
[riskiest assumption playbook](docs/RISKIEST_ASSUMPTION_PLAYBOOK.md).

## Figure 0. Two connected pipelines

**Short alternative:** Pipeline A turns authorized evidence into a signed
release bundle. That bundle is the only automatic input to Pipeline B, which
turns scoped observations into operator decisions and frozen pilot indicators.
Pilot findings can start a new development revision only through human review.

```mermaid
flowchart LR
    accTitle: HydroShield two-pipeline architecture
    accDescr: Pipeline A qualifies authorized evidence, computes the equation and leakage receipts, selects the smallest justified detector, evaluates and calibrates it, benchmarks the target Mac, and produces a signed release bundle. The bundle is the only automatic connector to Pipeline B. Pipeline B validates the bundle and exact scope, evaluates a case, presents evidence to an operator, and freezes pilot outcomes. Development indicators include completeness, validity, zero leakage, shift diagnostics, model quality, calibration, parity, latency and memory. Pilot indicators include acknowledgement time and coverage, false and total review burden, missed events, citation quality and service reliability. Pilot findings return only as a human-approved new revision, never as automatic online training.

    subgraph A["Pipeline A — evidence to release"]
        A1["Authority + immutable inventory"] --> A2["Contracts, quarantine, canonical tables"]
        A2 --> A3["Equation receipt + grouped split"]
        A3 --> A4["Baseline / optional justified model"]
        A4 --> A5["Grouped evaluation + calibration + Mac benchmark"]
        A5 --> BUNDLE["Signed release bundle"]
        IA["Indicators: C, V, L=0, PSI; recall/burden; calibration; parity; p95/RSS"] -.-> A5
    end

    subgraph B["Pipeline B — release to pilot evidence"]
        BUNDLE --> B1{"Bundle + runtime + scope valid?"}
        B1 -->|No| HOLD["Health only / HOLD"]
        B1 -->|Yes| B2["Scoped case + approved SOP evidence"]
        B2 --> B3["Operator acknowledgement + disposition"]
        B3 --> RESULT["Frozen case and pilot metric tables"]
        IB["Indicators: median/p90 time; coverage; false/total reviews per eligible day; misses; citation and service reliability"] -.-> RESULT
    end

    RESULT -. "human-approved new data/protocol revision" .-> A1
```

### Long description

**Pipeline A.** Written authority and an immutable source inventory feed
source-specific contracts. Invalid records are quarantined with reasons, while
accepted records remain in separate canonical tables. A revision-bound equation
receipt records completeness, validity, zero group leakage and diagnostic PSI.
The smallest justified detector is then selected: transparent rules and robust
station baselines first, with an optional trained model only when target evidence
supports it. Grouped evaluation, calibration, artifact parity and a target-Mac
benchmark precede human promotion. The output is one signed release bundle.

**Connector.** The signed bundle is the only automatic connection. It binds the
data, detector/model, calibration, evaluation, policy, scope and runtime
revisions with hashes and approval. Missing or invalid bundles leave Pipeline B
in health-only mode. Training code and notebooks are not runtime dependencies.

**Pipeline B.** The service validates the bundle, runtime and exact scope, then
evaluates source references and effective approved procedure evidence. A
qualified operator owns acknowledgement and disposition. Frozen case and metric
tables report median and p90 acknowledgement time, coverage, false and total
reviews per independently registered eligible station-day, missed events,
citation quality and supporting service reliability measures.

**Feedback.** Pilot results never retrain a model automatically. A human may
approve a new data or protocol revision, which starts a new Pipeline A cycle
with a new holdout and approval. This preserves the evidence boundary. The
decision and full input/output contracts are in
[`ADR-004`](docs/ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md).

## Figure 1. Product scope and decision authority

**Short alternative:** A frozen detector can turn valid sensor or SCADA evidence
into a trigger; a laboratory result triggers only with an approved abnormal
interpretation. Camera is optional; the core public satellite branch remains
non-triggering context and may be unavailable. Scoped policy and hard
governance checks precede formatting; humans retain confirmation and action.

```mermaid
flowchart TB
    accTitle: HydroShield product scope and decision authority
    accDescr: Validated IoT and SCADA evidence reaches a frozen anomaly detector. A laboratory record becomes a trigger only when it has an approved abnormal interpretation and decision basis. Camera evidence is optional; core public satellite evidence remains non-triggering context and can be unavailable. Effective scoped policy and an audit gate precede optional local formatting. Failures and valid summaries both end with a qualified human; only approved laboratory methods and authorities confirm hazards.

    IOT["Online sensors"] --> CI["Source contract"]
    SCADA["Read-only SCADA"] --> CS["Source contract"]
    LAB["Laboratory records"] --> CL["Source contract"]
    CAM["Optional camera"] --> CC["Source contract"]
    WEATHER["Core public satellite context\navailability-aware"] --> CW["Source contract"]

    CI --> DETECTOR["Frozen rules or approved model"]
    CS --> DETECTOR
    DETECTOR --> TRIGGER{"Validated anomaly trigger in window?"}
    CL --> LABSTATUS{"Approved abnormal interpretation?"}
    LABSTATUS --> TRIGGER
    CC --> CONTEXT["Optional validated context"]
    CW --> CONTEXT

    TRIGGER -->|No| REVIEW["Human review / insufficient evidence"]
    TRIGGER -->|Yes| CASE["Exact-scope reference-only case"]
    CONTEXT --> CASE
    POLICY["Approved effective policy"] --> FILTER["Jurisdiction + basin pre-filter"]
    FILTER --> GATE{"Evidence, scope, policy, citations valid?"}
    CASE --> GATE
    GATE -->|No| REVIEW
    GATE -->|Yes| FORMAT["Optional local formatter"]
    FORMAT --> CHECK{"Schema, claim and actions valid?"}
    CHECK -->|No| REVIEW
    CHECK -->|Yes| SUMMARY["Cited possible-incident summary"]
    REVIEW --> HUMAN["Qualified operator / authority"]
    SUMMARY --> HUMAN
    HUMAN --> ACTION["Sampling, escalation or other approved procedure"]
    LAB -. "approved methods support confirmation" .-> HUMAN
```

### Long description

**Overview.** The diagram separates incident detection, contextual evidence,
policy retrieval, language formatting, and accountable action. The main claim is
that a camera is not required to open a water-quality case and cannot identify a
contaminant.

**Inputs and validation.** Online sensors and read-only SCADA first pass their
source contracts, then a frozen rule set or approved model decides whether an
anomaly exists. A laboratory record becomes a trigger only when the result is
valid and carries an explicit abnormal interpretation tied to an approved
method and decision basis. Normal laboratory results remain context. Camera and
climate/hydrology records pass their own contracts but enter the water-quality
case only as optional context. Every source preserves scope, timestamp,
revision, quality, units, and method/calibration fields where relevant.

**Decision path.** At least one validated anomaly trigger must fall within the
case window; record presence alone is insufficient. Otherwise the result is
insufficient evidence for human review. Valid records join only by reference
inside an exact station, basin, jurisdiction, and time scope. Separately,
approved policy is filtered by jurisdiction and basin.
The deterministic gate checks evidence, scope, policy currency, and later
citations. A failure goes to review. A pass may call a local formatter, whose
schema, claim ceiling, citations, and allowed actions are checked again.

**Conclusion and authority.** Both a cited summary and a review state end with a
qualified human. Sampling, escalation, plant action, and public communication
remain outside model authority. Laboratory records obtained through approved
methods can support human confirmation; no camera or online-sensor signal is a
contamination declaration.

## Figure 2. Local source, Colab GPU, and artifact promotion

**Short alternative:** The local repository is the source of truth. An
accessible local worksheet supports—but cannot replace—the accountable
duplicate review. Thin notebooks then run audits locally or orchestrate an
authorized Colab GPU job. Revision-linked artifacts return to the Mac and pass
parity, performance, and human release gates before edge use. An uncontrolled
partial CPU candidate is audited and held; it cannot bypass the controlled path.

```mermaid
flowchart LR
    accTitle: HydroShield compute and artifact lifecycle
    accDescr: Tested Python modules, configs, manifests and tests live in the local repository while real images and masks remain in controlled storage outside Git. Structural pairing and visual EDA have passed for the exploratory MaSTr bundle. A local keyboard-accessible worksheet binds the 22 duplicate contact sheets and 63 flagged samples by hash, supports all three allowed human decisions and exports JSON without external requests, but it cannot validate, issue a receipt or authorize training; accountable human acceptance is still pending. A separate partial CPU candidate and ONNX graph were found outside the controlled path. A read-only audit holds them because discovered label code makes sky and ignore pixels water, paths are machine-specific, dependency groups and hashes are missing, and no machine-readable run receipt binds the candidate to reviewed code. After human duplicate review, the controlled manifest, authorization and runtime hashes pass, a thin Colab notebook may run smoke and ten-image overfit gates before optional SegFormer training. Only revision-linked reports, calibration, locked evaluation and ONNX artifacts may enter local parity, runtime and human promotion gates.

    REPO["Local repository: .py + configs + tests"] --> LOCALNB["Local audit/evaluation notebook"]
    DATA["External immutable images + masks<br/>manifest assigns split roles"] --> LOCALNB
    LOCALNB --> CLEAN{"Pairing, quality slices,<br/>overlays and EDA receipt pass?"}
    CLEAN -->|Yes| AID["Accessible local worksheet<br/>22 groups · 63 samples<br/>JSON export · no authority"]
    AID --> DUP{"Hash-bound 22-group<br/>human review complete?"}
    CLEAN -->|No| HOLD["Hold and repair data/protocol"]
    DUP -->|No| HOLD
    DUP -->|Yes| READY{"Rights, hashes, schema<br/>and group rules pass?"}
    READY -->|No| HOLD["Hold and repair data/protocol"]
    READY -->|Yes, vision justified| KNB["Thin Colab NVIDIA GPU notebook"]
    REPO --> KNB
    DATA --> KNB
    RECEIPT["Dataset + checkpoint authorization receipt"] --> KNB
    KNB --> TRAIN["SegFormer smoke, overfit, grouped training"]
    TRAIN --> RETURN["Reports + hashes + calibration + ONNX"]
    RETURN --> VERIFY["Local held-out/parity/security checks"]
    VERIFY --> BENCH["8 GB Mac whole-path benchmark"]
    BENCH --> RELEASE{"Human release owner approves?"}
    RELEASE -->|No| HOLD
    RELEASE -->|Yes| EDGE["Local ONNX + scoped retrieval runtime"]
    EXT["External partial CPU weights + ONNX<br/>not in controlled run"] --> AUDIT["Read-only candidate audit<br/>hashes · labels · split · ONNX · receipts"]
    AUDIT -->|"invalid labels / ungrouped / no run receipt"| HOLD
    AUTO["AutoLabeler whole-image CSV"] --> REVIEW["Quarantined human review queue<br/>blank mask; excluded; not trainable"]
    REVIEW --> ANNOTATE["Human creates/verifies pixel mask<br/>records provenance + dependency group"]
    ANNOTATE -. "audited reviewed manifest only" .-> DATA
    ARCHIVE["TPU, QLoRA and TensorFlow"] -. "archived experiments" .-> HOLD
```

### Long description

**Overview.** The diagram distinguishes a notebook document from the compute
runtime behind its kernel. It also separates experiment orchestration from the
tested implementation.

**Local source of truth.** Python modules, configuration, tests, and aggregate
reports live in the local repository. Real images, masks, manifests and run
authorization stay in controlled storage outside Git. No repository
`dataset/train` or `dataset/test` folders are required: the manifest assigns
logical split roles. A local notebook imports tested modules to audit pairing,
quality slices, overlay alignment, groups and hashes. Structural pairing alone
does not prove capture independence. Structural and visual EDA have passed, but
human acceptance of the 22 duplicate-review groups is still pending. The typed
gate binds the source CSV, summary, every contact sheet, reviewer, UTC time,
attestations and complete group/sample partitions. It cannot decide the visual
question or turn dHash groups into publisher capture metadata. The separate
local worksheet has been browser-checked on desktop and mobile, makes no
external request and can export schema-shaped JSON. A test export passed the
server-side validator, but it was not a human decision and was not promoted.

**Remote acceleration.** Only after cleaning/EDA, rights, current input hashes,
schema, grouping and smoke checks pass, and the camera ablation justifies vision
work, may a thin notebook orchestrate a Colab NVIDIA GPU job. The current model
receipt authorizes only the pinned noncommercial thesis experiment; a changed
dataset, checkpoint, terms, purpose or evidence ceiling requires a new request
and receipt. Private utility data cannot enter remote compute unless
authorization explicitly names that environment. Training produces
revision-linked reports, checksums, calibration, and an ONNX candidate, which
return to the Mac.

**Uncontrolled candidate.** An external directory now contains a candidate
weight file and a structurally valid ONNX graph. Their presence is recorded, not
promoted. Discovered external loaders include a nonzero mapping that would label
every sky and ignore pixel as water, no receipt binds the candidate to reviewed
code, all split rows use machine-specific absolute paths, the CSVs have no
hashes or dependency groups, and the narrative report has no bound run receipt.
The fixed audit path therefore ends at hold. A changed weight hash is evidence
of changed bytes, not evidence of correct learning.

**Promotion.** Local checks measure untouched-group performance, ONNX/reference
parity, artifact safety, whole-path p50/p95 latency, peak RSS, and swap on the
named 8 GB Mac. A human release owner approves or holds the candidate.
AutoLabeler can rank images for human review, but the adapter forces every
suggestion to remain excluded, quarantined and training-ineligible. A human must
create or verify the pixel mask and record provenance plus a real dependency
group before the normal manifest audit can admit it. This human-reviewed
manifest is the sole interface between the annotation and segmentation
pipelines. TPU, QLoRA and TensorFlow remain archived paths, not dependencies of
the MVP.

## Figure 3. Shadow-pilot measurement and stopping rules

**Short alternative:** A frozen seasonal baseline and a read-only HydroShield
shadow period use the same anomaly and acknowledgement definitions. Results
report acknowledgement speed, coverage, false-review burden, misses, and slices;
traceability, safety, and workload stop rules can suspend the pilot.

```mermaid
flowchart TB
    accTitle: HydroShield climate-resilience evaluation
    accDescr: Operators and evaluators freeze definitions, a comparable baseline period, a pre-registered list of eligible station-days, workload budget, groups and stop rules before replay. Baseline and HydroShield shadow cases use the same timestamps and adjudication. The report compares acknowledgement delay and false reviews per eligible station-day, retains missing acknowledgements and missed events, slices results by site and conditions, and attributes service hours only when a case changed action.

    DEFINE["Freeze onset, acknowledgement and review episode"] --> BASE["Comparable seasonal baseline"]
    DEFINE --> SHADOW["Read-only shadow period"]
    DAYS["Pre-register eligible station/UTC-days; exclude only documented planned outages"] --> SHADOW
    BUDGET["Operator workload budget + stop rules"] --> SHADOW
    GROUPS["Frozen station/event groups and revisions"] --> SHADOW
    BASE --> COMPARE["Same definitions and adjudication"]
    SHADOW --> COMPARE
    COMPARE --> OUTCOME["Median + p90 acknowledgement minutes"]
    COMPARE --> COVER["Acknowledged / unacknowledged coverage"]
    COMPARE --> BURDEN["False + total reviews per eligible station-day"]
    COMPARE --> SAFETY["Missed events, sampling, escalation, outages"]
    OUTCOME --> SLICES["Site, season, weather, lighting, connectivity, source slices"]
    COVER --> SLICES
    BURDEN --> SLICES
    SAFETY --> SLICES
    SHADOW --> STOP{"Untraceable, cross-scope, unsafe confusion or budget exceeded?"}
    STOP -->|Yes| SUSPEND["Suspend pilot and investigate"]
    STOP -->|No| REPORT["Revision-linked thesis report"]
    SLICES --> REPORT
    REPORT --> ATTR{"Case demonstrably changed action?"}
    ATTR -->|No| NOCLAIM["No service-hour attribution"]
    ATTR -->|Yes| SECONDARY["Report secondary service outcome with audit trail"]
```

### Long description

**Overview.** The diagram shows a controlled before/shadow comparison for climate
adaptation. Faster acknowledgement is useful only when coverage and review
burden remain visible.

**Pre-registration.** Operators and evaluators define anomaly onset, authenticated
operator acknowledgement and one review episode. They pre-register every
eligible station/UTC-day with an expected monitoring opportunity; only
documented planned outages may be excluded. They also record a comparable
seasonal baseline, a workload budget, frozen station/event groups, artifact and
policy revisions, and stop rules before inspecting outcome changes.

**Measurement.** Baseline and read-only HydroShield shadow cases use the same
definitions and adjudication. The report includes median and p90 minutes,
acknowledgement coverage with unacknowledged cases retained, false and total
reviews per eligible station-day, missed events, sampling/escalation records,
and outages.
All results are split by site and relevant conditions to expose domain shift.

**Stopping and attribution.** The pilot suspends on untraceable evidence,
cross-scope joins, unsafe operator confusion, or workload-budget breach. Service
hours are reported as a HydroShield-associated secondary outcome only when the
audit trail shows a case changed operator action. Otherwise the report makes no
service-hour, litres-protected, or health attribution.

## Figure 4. Data engineering, endpoints, metrics, and graphs

**Short alternative:** Authorized raw sources enter an immutable, hashed intake
zone. Contract failures are quarantined; accepted records become source-specific
canonical tables and leakage-safe groups. Local replay is implemented; a future
authorized Colab run may produce revisioned model artifacts. Implemented FastAPI
contracts can return case and pilot summaries once governed inputs exist. Graphs
must use frozen audit tables. An external partial candidate exists but is held;
no promotable model or field result exists.

```mermaid
flowchart LR
    accTitle: HydroShield data-to-report lifecycle
    accDescr: Written authorization and a source inventory precede intake. Raw files are immutable and SHA-256 hashed. Source contracts route invalid records to quarantine and valid records to separate canonical tables. Frozen site, event, sequence and time-block groups create train, calibration and test manifests. Local replay is mandatory; an optional Colab GPU job is permitted only for public, sanitized or explicitly authorized image data and an approved model revision. A partial CPU candidate found outside this path is held because its labels, split and run evidence fail the controlled contract. A future valid release would feed the implemented FastAPI case endpoint. Governed operator outcome records and an explicit eligible-station-day table would feed the implemented non-persisting pilot-metrics endpoint. Both endpoints are fixture-tested contracts, not field evidence.

    AUTH["Written authorization + source inventory"] --> RAW["Immutable raw zone + SHA-256"]
    RAW --> CONTRACT{"Source contract passes?"}
    CONTRACT -->|No| QUAR["Quarantine + reason; never train"]
    CONTRACT -->|Yes| CANON["Separate canonical source tables"]
    CANON --> GROUP["Freeze site/event/sequence/time-block groups"]
    GROUP --> SPLIT["Train / calibration / test manifests"]
    SPLIT --> REPLAY["Local replay + smoke tests"]
    REPLAY --> DETECTOR["Versioned rules / approved model"]
    SPLIT --> COLAB{"Optional vision justified and Colab authorized?"}
    COLAB -->|Yes| GPU["Colab NVIDIA GPU training"]
    COLAB -->|No| HOLD["Remain local; no upload"]
    GPU --> ART["Hashed model + calibration + evaluation"]
    ART --> DETECTOR
    EXT["External partial candidate"] --> AUDIT["Read-only artifact + label + split audit"]
    AUDIT -->|Hold| QUAR
    DETECTOR --> CASEAPI["POST /cases/evaluate<br/>implemented · release gated<br/>no utility call yet"]
    CASEAPI --> OUTCOMES["Future governed operator<br/>acknowledgement + adjudication"]
    DAYS["Future pre-registered<br/>eligible station-days"] --> METRICAPI["POST /metrics/pilot/evaluate<br/>implemented · non-persisting<br/>fixtures only"]
    OUTCOMES --> METRICAPI
    METRICAPI --> TABLES["Frozen metric tables: median, p90, coverage, false/total reviews, misses"]
    TABLES --> GRAPHS["Accessible graphs + long descriptions"]
    GRAPHS --> THESIS["Revision-linked thesis and pilot report"]
```

### Long description

**Governed intake.** The lifecycle begins with written authorization and a
source inventory. Files are preserved in an immutable raw zone and identified
by SHA-256. Each source is validated independently. Failed rows go to quarantine
with a reason and cannot enter a model split. Accepted rows remain in separate
canonical camera, IoT, SCADA, climate, laboratory, incident, and policy tables.

**Development.** Site, incident, camera-sequence, and time-block dependencies are
frozen before train, calibration, and test assignment. Local replay and smoke
tests are mandatory. A Colab GPU is used only if the optional camera module is
justified and the attached data are public, sanitized, or explicitly authorized
for that runtime and the checkpoint revision is approved. TPU is archived. Every returned model, calibration,
evaluation, and manifest has a recorded revision and digest.
The external partial candidate does not satisfy this path: its mask mapping,
portable grouped manifest and run receipts fail the controlled contract, so it
remains an audit finding rather than an input to the detector.

**Endpoints and reporting.** The case endpoint evaluates scoped evidence without
controlling plant equipment. Authenticated acknowledgement and adjudication
records are joined with a separately pre-registered eligible-station-day table
at the pilot-metrics endpoint. The resulting frozen tables contain median and
p90 acknowledgement time, coverage, false and total reviews per eligible
station-day, and missed events. Graphs and thesis reports are derived from those
tables and retain lineage to the source, model, policy, site, and period.
The endpoints and metric functions are implemented and tested on fixtures, but
there is no approved release, authorised utility call, baseline table or field
result. `GET /health` may correctly return `NOT_READY`; process health is not
pilot readiness.

## Figure 5. Product benchmark boundary and ClimateBench v2

**Short alternative:** ClimateBench v2 evaluates ensemble climate projections;
HydroShield evaluates a utility evidence-review workflow. HydroShield adopts
ClimateBench's gate, holdout, provenance, out-of-distribution and scorecard
principles, but its product evidence comes only from target-utility cases,
operator outcomes and eligible station-days.

```mermaid
flowchart TB
    accTitle: ClimateBench v2 and HydroShield benchmark boundary
    accDescr: Two separate evaluation paths share methodological principles but not targets, datasets or scores. ClimateBench v2 takes forcing scenarios and multi-member climate-model output, applies physical admissibility, held-out observations and out-of-distribution climate tests, and reports a probabilistic climate scorecard for mid-century regional temperature and precipitation. HydroShield takes authorized utility source records and frozen protocols, applies authority, schema, scope, time, quality and policy gates, replays scoped cases, and reports acknowledgement time, coverage, review burden and missed events. A central method box transfers only gate-before-score, immutable holdout, provenance, out-of-distribution slices and multidimensional reporting. No ClimateBench result validates a drinking-water incident.

    subgraph CB["ClimateBench v2: climate-model benchmark"]
        CBI["Forcing scenarios + climate-model ensembles"] --> CBG["Physical entry tests"]
        CBG --> CBH["Held-out observations + paleo / perfect-model OOD tests"]
        CBH --> CBS["Probabilistic regional climate scorecard"]
    end

    subgraph HS["HydroShield: utility workflow benchmark"]
        HSI["Authorized sensor, SCADA, lab, incident, policy records"] --> HSG["Authority + source + scope + time + quality gates"]
        HSG --> HSR["Deterministic case replay + operator review"]
        HSR --> HSS["Acknowledgement, coverage, burden + misses"]
    end

    METHODS["Shared design principles only:\nentry gate; immutable holdout; provenance; OOD slices; multi-metric scorecard"]
    CBG -. methodological reference .-> METHODS
    METHODS -. adapted to utility protocol .-> HSG
    CBS --> NO["Not evidence of drinking-water incidents or HydroShield field impact"]
    HSS --> CLAIM{"Faster verified review within budget?"}
```

### Long description

**Separate questions.** The upper path is ClimateBench v2. It evaluates whether
an ensemble climate model credibly represents climate physics and probabilistic
regional temperature and precipitation change. Its evidence includes climate-
model experiments, observations reserved by date, paleoclimate information and
perfect-model experiments. The output is a climate-model scorecard.

The lower path is HydroShield. It evaluates whether a named utility can review
credible, exact-scope anomalies faster without an unacceptable false-review
burden. Its evidence begins with written authority and source-specific utility
records. Hard gates check schema, time, units, quality, scope and policy before
case replay. Authenticated operator acknowledgement, adjudicated reviews,
missed events and an independently registered eligible-station-day table form
the product scorecard.

**What transfers.** A dotted connection passes only evaluation-design
principles from ClimateBench v2 to HydroShield: admissibility before scoring, an
immutable holdout, provenance and leakage declarations, out-of-distribution
slices and multidimensional reporting. The climate variables, ensemble
requirements, CRPS scores, physical thresholds and held-out dates do not cross
the boundary.

**Conclusion.** A ClimateBench result cannot validate a drinking-water
incident, an operator workflow or HydroShield's climate impact. HydroShield's
thesis claim is supported only if the target-utility baseline/shadow comparison
shows faster verified review with adequate coverage and acceptable burden.

## Figure 6. Security, RAG, availability, and pilot-release boundary

**Short alternative:** HydroShield applies CIA controls and all six NIST CSF
functions to data, RAG and local service evidence. A pilot remains blocked
unless data, security, runtime and operator gates all pass; these gates do not
become extra product-impact indicators.

```mermaid
flowchart TB
    accTitle: HydroShield security and resilience release boundary
    accDescr: The current utility-approved local boundary contains evidence stores, the deterministic case engine, an exact-scope RAG path, an optional no-tools formatter and durable audit and outcome records. Confidentiality requires deny-by-default identity, roles, secure transport and protected storage. Integrity requires hashes, authenticated ingestion, approved effective policy, index lineage, citation and action gates, revocation and audit. Availability requires the deterministic template, manual utility procedure, monitoring, capacity evidence, backup, restore and incident exercises. NIST CSF functions govern the risk lifecycle around those controls. Data, security, runtime and operator gates join at a fail-closed pilot decision. Only operator outcomes feed the two headline product measures.

    subgraph LOCAL["Utility-approved local boundary"]
        DATA["Authorized evidence\n+ policy corpus"] --> CASE["Deterministic case\n and claim gates"]
        DATA --> INGEST["Authenticated corpus ingestion\n hash + scope + dates + approver"]
        INGEST --> INDEX["Exact-scope retrieval\n index lineage + revocation"]
        INDEX --> GROUND["Citation + approved-action\n + injection gates"]
        CASE --> GROUND
        GROUND --> FORMAT["Deterministic template\n optional no-tools formatter"]
        FORMAT --> HUMAN["Qualified operator"]
        AUDIT["Durable audit + outcome records"]
        DATA --> AUDIT
        CASE --> AUDIT
        INDEX --> AUDIT
        HUMAN --> AUDIT
    end

    C["Confidentiality:\nidentity, roles, transport, storage, deletion"] --> LOCAL
    I["Integrity:\nhashes, provenance, current policy, lineage, audit"] --> LOCAL
    A["Availability:\nmonitoring, fallback, capacity, backup, restore"] --> LOCAL

    CSF["NIST CSF 2.0:\nGOVERN · IDENTIFY · PROTECT\nDETECT · RESPOND · RECOVER"] -. current / target profile .-> C
    CSF -. current / target profile .-> I
    CSF -. current / target profile .-> A

    GD["Data gate"] --> RELEASE{"All pilot gates pass?"}
    GS["Security + RAG gate"] --> RELEASE
    GR["Runtime + recovery gate"] --> RELEASE
    GO["Operator protocol gate"] --> RELEASE
    RELEASE -->|No| BLOCK["Research only / human review\nno pilot release"]
    RELEASE -->|Yes| SHADOW["Bounded read-only shadow pilot"]
    SHADOW --> METRICS["Two headline measures only:\nacknowledgement time\nfalse reviews / eligible station-day"]
```

### Long description

**Local trust boundary.** The central box is the utility-approved local
environment. Authorized evidence enters the deterministic case engine. An
approved policy document follows a separate authenticated ingestion path that
records its hash, scope, effective dates and approver before indexing. Retrieval
applies exact metadata scope before similarity. Citation, allowed-action and
prompt-injection gates combine the retrieved evidence with the deterministic
case. The deterministic template remains available; a local model is an
optional no-tools formatter. A qualified operator remains the decision maker.
Evidence, ingestion, cases, retrieval and operator outcomes all create durable
audit records.

**CIA and risk lifecycle.** Confidentiality controls named identity, roles,
transport, storage, retention and deletion. Integrity controls hashes,
provenance, policy currency, index lineage, revocation, citation/action
validation and audit. Availability controls monitoring, deterministic and
manual fallback, measured capacity, backups, restoration and incident
exercises. The NIST CSF 2.0 functions GOVERN, IDENTIFY, PROTECT, DETECT, RESPOND
and RECOVER organize the current and target evidence around all three lenses.
The diagram does not represent NIST certification or Brazilian legal approval.

**Release and measurement.** Four independent arrows feed the fail-closed pilot
decision: authorized data, security and RAG, runtime and recovery, and operator
protocol. If any gate fails, the system remains research-only and routes work to
a human. If all gates pass, it may enter a bounded read-only shadow pilot. Only
authenticated operator outcomes then feed the two headline measures: time to
acknowledgement and false reviews per independently registered eligible
station-day. Security, uptime, model fluency and satellite scores do not become
extra climate-impact measures.

**Conclusion.** The existing local architecture is useful research evidence but
not yet pilot-ready. RAG increases the integrity and availability burden because
the corpus, index and formatter can each fail. A pilot decision requires
objective evidence for all four gates while preserving the operator and
laboratory authority boundary.

IBM's [RAG overview](https://www.ibm.com/think/topics/retrieval-augmented-generation)
is background for the knowledge-base, retrieval, integration and generation
separation. HydroShield's stricter exact-scope, release, citation, action and
human-authority controls are project decisions defined in
[`ADR-003`](docs/ADR-003-SECURITY-RESILIENCE-AND-RAG-READINESS.md),
[`ADR-004`](docs/ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md), and the
[`technical guide`](docs/TECHNICAL_GUIDE.md).

## Figure 7. Core public satellite-context contract

**Short alternative:** The current package has one native-cell GPM
accumulation plus one processed Sentinel-1 and one processed Sentinel-2 item. A future authorised study may compare the same cases with satellite
context hidden and shown. Satellite outputs never confirm drinking-water
contamination or prove operator benefit.

```mermaid
flowchart LR
    accTitle: HydroShield core public satellite-context contract
    accDescr: The current run has 48 IMERG half-hour values at one native grid cell with 1.675 mm total, one Sentinel-2 Level-2A item with quality-masked NDWI and MNDWI arrays, and one Sentinel-1 RTC item with aligned VV and VH backscatter summaries. Water thresholds, event truth and independent review are missing. Every result retains provider, collection, item, asset, time, processing revision, AOI, grid and quality information. A future paired ablation may compare the same authorised cases with satellite context hidden and shown. No satellite value identifies contamination or proves operator benefit.

    GPM["GPM IMERG\n48 half-hours at one native cell"] --> PA["1.675 mm on 2023-09-09 UTC\ncoverage for one cell"]
    S2["Sentinel-2 L2A now\n1 processed item"] --> OPT["NDWI / MNDWI arrays now\ncalibrated fraction + change later"]
    S1["Sentinel-1 RTC now\n1 aligned VV/VH item"] --> SAR["Backscatter summaries now\nreviewed radar water fraction later"]

    PA --> PROV["Traceable context record\nprovider · collection · item · asset\nAOI · UTC · processing · CRS/grid\nquality · valid fraction · group"]
    OPT --> PROV
    SAR --> PROV
    OPT --> GAP{"Aligned optical/radar\ndisagreement acceptable?"}
    SAR --> GAP
    GAP -->|No or undefined| REVIEW["Human review / context unavailable"]
    GAP -->|Yes| PROV

    PROV --> READY{"Co-temporal event reference,<br/>thresholds and review ready?"}
    READY -->|No · current state| REVIEW
    READY -->|Yes · future| HIDE["Frozen cases\nsatellite context hidden"]
    READY -->|Yes · future| SHOW["Same frozen cases\nsatellite context shown"]
    HIDE --> COMPARE["Paired comparison\nevidence completeness · routing\nacknowledgement · review burden"]
    SHOW --> COMPARE
    COMPARE --> CEILING["Claim ceiling: climate context only\nnot contaminant identity or potability"]
```

### Long description

**Sources and equations.** GPM IMERG supplies precipitation rates for
one native 0.1° cell on 2023-09-09 UTC. The implemented function integrates
rate times interval duration and records 48/48 intervals and 1.675 mm. A
median/MAD anomaly requires an identified reference scale. Sentinel-2 Level-2A currently supplies surface reflectance for NDWI
and MNDWI; a calibrated water fraction and change from a frozen baseline remain
future work. Sentinel-1 currently supplies aligned VV/VH backscatter summaries;
a reviewed radar water mask and fraction do not yet exist.

**Provenance and review.** Each derived value retains provider, collection,
item, asset, acquisition time, processing revision, AOI, CRS/grid, resolution,
quality-mask revision, valid fraction and spatial-temporal dependency group.
Insufficient coverage, missing scale, alignment failure or unresolved optical-
radar disagreement makes the context unavailable and routes the record to
review. Thresholds are frozen on development evidence; no universal cutoff is
assumed.

**Comparison and conclusion.** In a future authorised study, the same frozen cases are evaluated twice: once
with satellite context hidden and once shown. The comparison first measures
evidence completeness, routing changes and operator confusion, then the same two
product outcomes used elsewhere. Satellite metrics do not become a third impact
measure. The current controlled run goes further than fixtures: it has one
pinned real Sentinel-1 item, one Sentinel-2 item, aligned arrays, quality
filtering, derived NDWI/MNDWI rasters, hashes and an equation receipt. The
native IMERG observation day differs from the Sentinel scene dates.
Independently accepted thresholds, a co-temporal event reference and an
operator ablation remain outstanding. The current package is in
`~/Desktop/HydroShield-data/satellite/itajai_blumenau_research_aoi_v1`.
The accepted decision and sources are in
[`ADR-005`](docs/ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md).
## Figure 8. Public benchmark rehearsal boundary

**Short alternative:** Two public sources rehearse data contracts and grouped
evaluation; neither can prove contamination, operator benefit or climate
impact.

```mermaid
flowchart LR
    accTitle: Public benchmark to authorized utility evidence
    accDescr: Mendeley telemetry and one future pinned ANA station export are independently hashed, validated and grouped before splitting. Their public-data receipts can support completeness, validity, zero-leakage and diagnostic-shift evidence. Conformal abstention needs a pre-registered endpoint and calibration split. Edge runtime needs a frozen payload and named Mac. Operator acknowledgement time and false reviews per eligible station-day cannot be computed from these public sources and remain reserved for an authorized utility shadow study.

    M["Mendeley V1"] --> S["Source-specific contracts"]
    A["ANA exact export<br/>selection pending"] --> S
    S --> Q["Cj + Vj"]
    Q --> L["Grouped split<br/>L = 0"]
    L --> P["PSI diagnostic"]
    P --> C["Conformal endpoint<br/>not yet frozen"]
    C --> E["Mac runtime profile<br/>not yet run"]
    E --> R["Public rehearsal receipt"]
    R -. "separate authorization" .-> U["Future utility study<br/>R_time + F_review"]
```

**Long description:** Mendeley and ANA records retain separate provenance,
units, methods, clocks and grouping definitions. Each exact source is hashed
before transformation. Expected observations determine completeness and
validity denominators. Dependency groups are assigned before splitting, and a
group may not cross partitions. PSI reports shift without a universal pass
threshold. Calibration and abstention are unavailable until an endpoint is
defined. Public receipts cannot be promoted to drinking-water safety, operator
workflow or climate-impact evidence.
