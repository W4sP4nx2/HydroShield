# HydroShield thesis readiness walkthrough

Status date: 2026-11-27  
Current phase: **contract- and fixture-tested; not target-data, model, service, or field validated**

## Executive decision

HydroShield is contract- and fixture-ready for a later controlled target-data
audit, but the project owner has directed us to train and benchmark on public
data before approaching a utility. Public research training may proceed when
source, checkpoint, compute and independent-test gates pass; target-model
training, ONNX promotion, incident analysis and utility outcome claims remain
blocked until their separate evidence gates pass. The
critical missing evidence is permissioned target-utility data with source
dictionaries, independent expected-observation and eligible-station-day
registries, frozen outcome definitions, grouped splits, and a real pilot design.

The equations are now executable contracts rather than prose. Completeness,
validity, group leakage and diagnostic-only PSI are combined into a
revision-bound receipt. That receipt is a required input to the deterministic
pre-training review. A Gemini review worker is optional and advisory; it can add
a hold or escalation but cannot authorize training, remove a blocker, publish a
model, call tools, or control equipment.

## Readiness ladder

This ladder describes the **later target-utility path**, not a prerequisite for
the independent public-data research benchmark. Public benchmark results cannot
establish utility performance or replace the target evidence below.

**Short description:** HydroShield advances from authorized target data through
equation-checked preparation, grouped model evaluation, signed edge release and
shadow-pilot outcomes; every failed gate holds the candidate, while optional
Gemini review sits outside the authority path.

```mermaid
flowchart LR
    accTitle: HydroShield data, model and service readiness ladder
    accDescr: Written authority and immutable raw data feed source contracts and an independent expected-observation registry. The equation receipt checks completeness, validity and zero group leakage while PSI remains diagnostic. Passing evidence and human approval permit a bounded training job. Grouped evaluation, calibration, ONNX parity and a target-Mac benchmark feed a signed release. A health-gated service can then run in shadow mode. An authorized operator study requires actual acknowledgements, adjudicated reviews and an independent eligible station-day registry. Any failed gate returns to hold. Optional Gemini review receives aggregate receipts only and cannot authorize any transition.

    A["Written authority + immutable source inventory"] --> D["Data contracts + expected-observation registry"]
    D --> E{"Equation receipt passes?"}
    E -->|No| H["HOLD: repair evidence"]
    E -->|Yes| P{"Production evidence + matching human approval?"}
    P -->|No| H
    P -->|Yes| T["Bounded baseline or model training"]
    T --> M{"Grouped test + calibration + parity + Mac budget pass?"}
    M -->|No| H
    M -->|Yes| R["Signed release bundle"]
    R --> S{"Runtime, exact scope and policy snapshot pass?"}
    S -->|No| H
    S -->|Yes| SH["Shadow service; no plant control"]
    SH --> O["Authorized operator study + eligible station-days"]
    O --> C["Conditional thesis result"]
    G["Optional Gemini aggregate review"] -. "may add HOLD / ESCALATE" .-> P
    G -. "never authorizes" .-> T
```

### Structured long description

The first stage requires written authority, source dictionaries, a native-format
sample and an immutable inventory. Each source keeps its own contract. An
expected-observation registry is created independently of arrived rows. The
equation receipt then records completeness, contract validity, group leakage and
PSI against one candidate revision. Completeness and validity use thresholds
frozen in the source protocol; zero group leakage is mandatory; PSI reports
distribution shift but cannot approve or reject the candidate by a generic
threshold. A deterministic review checks the same revision, source readiness,
split audit, training mission and role capabilities. Only production evidence
plus a matching named human approval permits a bounded job. The returned model
must pass untouched grouped evaluation, calibration, ONNX parity and target-Mac
latency/memory tests before a human signs a release bundle. The service unlocks
analysis only when the bundle, runtime, exact scope and effective policy all
validate. Silent shadow replay can produce simulated cases and workload estimates. An
authorized operator study is needed for human acknowledgement and adjudication
records. The result is conditional on a comparable baseline and independent
eligible station-day denominator. Optional Gemini review sees aggregate
receipts only and has no transition authority. This two-part description follows
the [W3C complex-image pattern](https://www.w3.org/WAI/tutorials/images/complex/).

## CIA security foundation and AI-literacy roles

The CIA triad is an explanatory security model, not a single score. HydroShield
maps **confidentiality** to limits on who can see utility evidence and secrets,
**integrity** to proof that data, code, policy and model evidence has not been
changed or misrepresented, and **availability** to safe, observable service
behavior under failures. Protecting secrecy while using tampered labels, or
shipping a correct model that cannot fail safely, does not pass the thesis case.

The secondary [CIA literature review](https://doi.org/10.5281/zenodo.10464076)
is used only for conceptual background. Risk governance is organized by the
official [NIST CSF 2.0](https://doi.org/10.6028/NIST.CSWP.29) functions GOVERN,
IDENTIFY, PROTECT, DETECT, RESPOND and RECOVER; the
[NIST SP 800-53 Rev. 5 catalog](https://csrc.nist.gov/pubs/sp/800/53/r5/upd1/final)
can support later control selection. [NIST SP 800-82 Rev. 3](https://doi.org/10.6028/NIST.SP.800-82r3)
sets the OT/SCADA reliability and safety boundary. HydroShield does not claim
NIST certification or complete implementation; the utility must select,
implement and assess applicable controls in its own scope.

The [Bitsight framework overview](https://www.bitsight.com/blog/top-cybersecurity-frameworks-to-reduce-cyber-risk)
is retained as practitioner background for an important distinction: a
voluntary framework, certifiable standard, attestation, contractual requirement
and law have different authority and scope. It cannot establish HydroShield
compliance. For this thesis, the machine-readable
[NIST CSF current/target profile](../configs/nist_csf_profile.yaml) structures
risk evidence, while SP 800-53 is the detailed control catalog; neither link
replaces implementation evidence or an independent assessment.

Stanford's [AI Literacy for Educators](https://online.stanford.edu/courses/gse-xplex0001-ai-literacy-educators)
uses User, Developer and Critic perspectives and emphasizes principled,
context-aware decisions, including bias, fairness, misinformation and
environmental impact. HydroShield adapts those perspectives as a review
discipline, not as validation of a water system:

- **User:** the duty operator can understand the evidence, uncertainty,
  limitations, citations and required human decision.
- **Developer:** the data/model/service builder supplies contracts, provenance,
  tests, resource measurements and a rollback path.
- **Critic:** an independent reviewer challenges leakage, missing groups,
  misleading visualizations, hallucinated explanations, unequal site/season
  performance, privacy exposure and unsupported impact claims.

**Short description:** HydroShield applies confidentiality, integrity and
availability across operator, builder and independent-critic perspectives; each
produces evidence, and no AI agent owns approval.

```mermaid
flowchart TB
    accTitle: HydroShield CIA and AI-literacy review matrix
    accDescr: Confidentiality, integrity and availability are checked from three perspectives. The operator checks necessary access, understandable evidence and safe fallback. The developer implements least privilege, environment-only secrets, hashes, revision binding, tests, health checks and recovery. The independent critic tests data exposure, prompt injection, tampering, leakage, misleading claims, resource exhaustion and provider outages. Results enter a human-owned release decision; an AI agent can only add a hold or escalation.

    subgraph CIA["CIA security objectives"]
        C["Confidentiality: least data and access"]
        I["Integrity: authentic, revision-bound evidence"]
        A["Availability: safe service and recovery"]
    end
    subgraph ROLES["AI-literacy perspectives"]
        U["User: operator comprehension and safe action"]
        D["Developer: contracts, tests and controls"]
        K["Critic: independent challenge and negative tests"]
    end
    C --> U
    C --> D
    C --> K
    I --> U
    I --> D
    I --> K
    A --> U
    A --> D
    A --> K
    U --> H{"Human release owner"}
    D --> H
    K --> H
    G["Optional Gemini advisory"] -. "HOLD / ESCALATE only" .-> K
```

### Structured long description

The diagram has two groups. The first contains confidentiality, integrity and
availability. The second contains the adapted AI-literacy perspectives:
operator as User, engineering team as Developer and an independent Critic.
Every security objective is examined from every perspective. For
confidentiality, the operator sees only necessary scoped evidence, the
developer enforces least privilege and environment-only secrets, and the critic
tests data exfiltration and prompt injection. For integrity, the operator sees
citations and uncertainty, the developer uses hashes, revision binding and
typed contracts, and the critic tests tampering, split leakage and unsupported
claims. For availability, the operator receives an explicit degraded state, the
developer implements health-only fallback and recovery, and the critic tests
provider outage, resource exhaustion and stale dependencies. The three roles
submit evidence to a human release owner. Gemini can help the Critic identify a
risk but cannot approve, execute a tool or override a deterministic result.

### CIA evidence checklist

| Objective | HydroShield control evidence | Thesis-breaking gap |
| --- | --- | --- |
| Confidentiality | Written scope, least-privilege role matrix, raw data outside Git, encrypted approved transfer/storage, environment-only credentials, redacted aggregate Gemini packet and exact-basin filters | Raw utility data or keys in notebooks, prompts or logs; unrestricted provider use; cross-basin retrieval |
| Integrity | Source SHA-256 inventory, immutable raw package, quarantine reasons, expected-row registry, equation-receipt digest, zero split leakage, clean Git revision, signed release and audit trail | Mutable source files, untraceable cleaning, hidden exclusions, stale approval, tampered policy/model or agent output treated as fact |
| Availability | Health-only state, deterministic baseline independent of Gemini, local edge path, bounded resources, backup/recovery and incident procedures, cold/warm Mac benchmark | Provider/key outage stops detection, fail-open analysis, no recovery test, memory/swap failure or unavailable operator workflow |

Relevant NIST SP 800-53 control families include Access Control, Identification
and Authentication, Audit and Accountability, Configuration Management,
Contingency Planning, Incident Response, System and Communications Protection,
System and Information Integrity, and Supply Chain Risk Management. The thesis
must record a tailored control-to-evidence matrix rather than claiming that a
framework link itself supplies security.

## Equation contracts and operational role

| Contract | Implemented operation | Lifecycle decision | Required proof before thesis use |
| --- | --- | --- | --- |
| Completeness (C_j=N_{observed}/N_{expected}) | `data_quality_rates` | Shows whether expected monitoring opportunities arrived | Independent expected registry, named source/period, counts and rate |
| Validity (V_j=N_{valid}/N_{expected}) | `data_quality_rates` | Shows how many expected records passed source contract | Unit, method, range, calibration and quality rules frozen before audit |
| Group leakage (L=\sum_g I(|S_g|>1)) | `group_split_leakage` | Hard pre-training hold when any dependency group crosses a split | Largest defensible facility/time or site/camera/sequence/event group; separate duplicate audit |
| PSI | `population_stability_index` | Diagnoses station, season or period shift | Bins frozen on reference data, epsilon recorded, counts by bin; no universal pass threshold |
| Revision-bound receipt | `build_pretraining_equation_receipt` | Joins the four data contracts to one candidate and SHA-256 | Matching candidate revision, untampered digest and pre-registered quality thresholds |
| Acknowledgement reduction (R_{time}) | `acknowledgement_time_comparison` plus coverage summary | Tests the primary workflow outcome | Baseline/pilot definition, acknowledged and unacknowledged counts, common follow-up and censoring sensitivity |
| False reviews per station-day (F_{review}) | `false_reviews_per_station_day` | Tests operator burden | Unique review episodes, independent eligible station-day registry and pre-registered workload budget |

The first four contracts can block training. The final two are post-deployment
pilot outcomes and must not be fabricated as pre-training targets.

## End-to-end foundational pipeline

This diagram describes the later authorized target workflow. Public-data
waterline training and an independent benchmark can happen earlier as a
separate research track; camera context remains optional in the target product.

**Short description:** Source-specific utility records are inventoried and
cleaned without silent deletion, audited with the thesis equations, evaluated by
a transparent telemetry baseline before any optional vision model, then released
through a signed ONNX/service gate and measured in shadow mode.

```mermaid
flowchart TB
    accTitle: HydroShield foundational data-to-pilot pipeline
    accDescr: Authorized IoT, SCADA, laboratory, incident, policy, climate and optional camera sources remain separate. A source inventory and contracts feed quarantine and canonical tables. EDA and frozen definitions create expected-observation, group, split and eligible-day registries. The equation receipt and duplicate audit gate a transparent telemetry baseline. Optional camera segmentation is trained only after an ablation justifies it. Grouped evaluation, calibration, ONNX parity and Mac benchmarking precede a signed release. The local service retrieves exact-scope policy and routes a possible incident to a human. An authorized operator study provides acknowledgement and false-review outcomes; silent shadow replay alone does not measure human acknowledgement. Gemini may review aggregate evidence but never raw data or operational tools.

    subgraph INPUTS["Authorized source plane"]
        IOT["IoT"]
        SCADA["SCADA"]
        LAB["Laboratory"]
        INC["Incident + acknowledgement"]
        POLICY["Approved SOP revisions"]
        CLIMATE["Climate / hydrology context"]
        CAMERA["Optional camera + reviewed masks"]
    end
    INPUTS --> INV["Immutable inventory + hashes + dictionaries"]
    INV --> CONTRACTS["Source-specific contracts"]
    CONTRACTS --> Q["Quarantine with reason codes"]
    CONTRACTS --> CANON["Canonical source tables; no silent imputation"]
    CANON --> EDA["EDA: missingness, units, clocks, ranges, groups, labels"]
    EDA --> REG["Expected rows + dependency groups + eligible days"]
    REG --> EQ["Equation receipt + duplicate audit"]
    EQ --> BASE["Operator limits + station median/MAD baseline"]
    BASE --> ABLATE{"Does optional vision add held-out value?"}
    ABLATE -->|No| EVAL["Grouped evaluation + calibration"]
    ABLATE -->|Yes| VISION["SegFormer-B0 grouped training"]
    VISION --> EVAL
    EVAL --> EXPORT["FP16 ONNX + parity + target-Mac benchmark"]
    EXPORT --> RELEASE["Signed revision-bound release bundle"]
    RELEASE --> SERVICE["Health-gated local service + exact-scope SOP"]
    SERVICE --> HUMAN["Qualified operator decision"]
    HUMAN --> PILOT["Authorized operator outcomes + denominators"]
    PILOT --> THESIS["Conditional thesis analysis"]
    GEMINI["Optional Gemini aggregate reviewer"] -.-> EQ
    GEMINI -.-> EVAL
```

### Structured long description

IoT, SCADA, laboratory, incident, policy, climate and optional camera inputs
enter as separate authorized sources. Each has an immutable inventory, hashes
and dictionary. Contract failures are quarantined with reason codes; they are not
deleted as outliers or silently imputed. Accepted records form source-specific
canonical tables. EDA checks missingness, units, time alignment, physical
ranges, group sizes and label provenance. It creates four independent control
tables: expected observations, dependency groups, split assignments and eligible
station-days. The equation receipt plus duplicate audit gates a transparent
operator-limit and median/MAD baseline. Camera segmentation is attempted only if
an ablation shows it could improve the workflow. Every candidate undergoes
grouped evaluation and calibration. A vision model also needs FP16 ONNX parity
and whole-path measurements on the named 8 GB Mac. A signed bundle locks the
model, calibration, policy and scope revisions. The local service can retrieve
exact-scope SOP evidence and route a possible incident to an operator, but it
has no plant-control path. An authorized operator study and the independent denominator feed the
acknowledgement and false-review equations; silent shadow replay alone cannot
measure human acknowledgement. Gemini is an optional advisory
reviewer of aggregate evidence and is not a data-cleaning, modeling or decision
engine.

## Data-ready checklist

All boxes must be backed by a versioned receipt, not a notebook screenshot.

- [ ] Written authorization names jurisdiction, sources, purpose, retention,
  approved compute environments and permitted outputs.
- [ ] Native-format sample, dictionary, source owner, extraction timestamp and
  SHA-256 inventory exist for every source.
- [ ] Raw files are immutable and outside Git; quarantine and canonical outputs
  are revisioned separately.
- [ ] Units, methods, calibration status, time zone, asset/station identity,
  quality flags and scope keys are mapped without guessing.
- [ ] Expected observations are generated independently of arrived rows.
- [ ] Completeness and validity thresholds are frozen by source and critical
  field before the target audit.
- [ ] Invalid records retain a reason code; statistical outliers are not deleted
  merely because they are surprising.
- [ ] Facility/time and site/camera/sequence/event dependency groups are frozen.
- [ ] Byte-identical and near-duplicate overlap are audited separately from
  group leakage.
- [ ] Anomaly onset, acknowledgement, review episode, eligible station-day,
  planned-outage exclusion and adjudication rules are signed off.
- [ ] EDA is regenerated from frozen canonical tables and includes denominators,
  missingness patterns, units/ranges, temporal gaps, group sizes, label sources,
  station/season slices and duplicate findings.
- [ ] Revision-bound equation receipt validates and reports zero split leakage.

Current state: code and synthetic fixtures pass; every target-data item above is
still external evidence and therefore open.

## Model-ready checklist

- [ ] A transparent operator-limit plus station median/MAD baseline is frozen.
- [ ] Primary metric, secondary metrics, slices, workload constraint, stop rules
  and comparison design are pre-registered.
- [ ] Development, calibration and untouched test groups are frozen before
  fitting transforms or thresholds.
- [ ] Pre-training review uses production evidence, an attached clean HydroShield
  Git revision, valid hashes and a matching named human approval.
- [ ] Any optional camera model passes label audit, ten-image overfit, grouped
  target-site holdout and a one-change-at-a-time loss ablation.
- [ ] Results report uncertainty, event recall, missed events, review burden,
  calibration, station/season/failure slices and baseline comparisons.
- [ ] PSI is reported as a diagnostic; its threshold is not tuned on the test set.
- [ ] FP16 ONNX parity uses the same shared preprocessing tensor and passes the
  frozen tolerance.
- [ ] The model card records data, code, environment, seed, artifacts, hashes,
  exclusions and claim ceiling.

Current state: model/evaluation functions and fixtures exist; no target model,
calibration artifact, untouched target result or ONNX candidate exists.

## Service-MVP-ready checklist

- [ ] Signed release bundle validates model, calibration, preprocessing, policy,
  source contract, capability and scope revisions.
- [ ] Runtime contains no PyTorch, Transformers, ADK or Gemini SDK.
- [ ] Whole-path cold/warm latency, p50/p95, peak RSS, swap, failure recovery and
  concurrency are measured on the named 8 GB Mac.
- [ ] Missing, stale, tampered or cross-scope artifacts leave health diagnostics
  available but incident analysis disabled.
- [ ] Exact-scope policy retrieval is citation-complete and stale/cross-basin
  negative tests pass.
- [ ] Operator identity, acknowledgement and disposition records are immutable
  and auditable.
- [ ] No endpoint, agent or model can mutate plant controls or publish a model.
- [ ] Shadow-mode stop rules and workload budget are approved before the pilot.

Current state: fail-closed service contracts and fixture tests exist; there is no
signed target release, target-Mac benchmark, approved SOP corpus or shadow pilot.

## Optional Gemini critic and isolated ADK replay

The adapter in `hydroshield.agentic_review` is useful only for reviewing a
small aggregate evidence packet for contradictions or overlooked risks. It does
not make the detector more intelligent and does not improve training compute.

Deployment rules:

1. Use `docs/notebooks/requirements-agents.txt` in a separate model-free
   replay environment. Run the native Gemini SDK in a separate advisory
   environment. Replay details (`outputs/HydroShield-agent-replay.md`).
2. Supply `GEMINI_API_KEY` through the worker process environment. Never store it
   in a notebook, `.env` committed to Git, browser bundle, log or evidence packet.
3. Select the reviewed model explicitly in worker configuration; do not rely on
   a silently changing provider default.
4. Send only the aggregate packet produced by `build_advisory_packet`.
5. Use structured JSON output and locally validate every field and citation.
6. Expose no function tools. The implementation supplies no tool declaration.
7. Record provider/model/config revision, request hash, response hash, latency,
   cost and human disposition for any evaluated trial.
8. Compare the worker with the deterministic review on a frozen case set. Adopt
   it only if it improves review time or coverage without added leakage or unsafe
   decisions.

Google's SDK supports JSON-schema output, but its documentation still requires
application-side validation. ADK's safety guidance explicitly identifies prompt
injection, hallucination and data-exfiltration risks. Therefore Gemini advisory output
can only add `HOLD`, `ESCALATE` or `NO_NEW_BLOCKER`; it never emits `APPROVE`.

## Thesis failure conditions

| Failure | Why it invalidates or weakens the thesis | Required correction |
| --- | --- | --- |
| Public proxy rows are presented as target validation | They lack target station, time, unit, method, grouping and outcome provenance | Limit them to pipeline fixtures; obtain permissioned target evidence |
| Expected rows are inferred from received rows | Missing observations disappear from the denominator | Freeze an independent monitoring registry |
| Random row split or frame split | Site, season, event or sequence leakage inflates performance | Group by the largest dependency unit; require (L=0) |
| Cleaning removes hard cases as “outliers” | The model is evaluated on an easier artificial distribution | Quarantine with reasons; retain physical anomalies and missingness slices |
| PSI 0.10/0.25 is claimed as universal truth | Those values are heuristics and not validated for this utility | Freeze bins, report PSI diagnostically, investigate by domain slice |
| Accuracy/AUC is the only metric | Rare misses, calibration and operator burden remain hidden | Use event recall under a written review budget plus calibration and slices |
| Gemini is treated as ground truth or deployment intelligence | It can hallucinate, leak data and create correlated approval theater | Keep deterministic gates and human authority; run aggregate advisory ablation |
| API key or raw utility records enter notebooks/prompts | Credential and infrastructure data leakage can end the study | Environment-only key, redacted aggregate packet, provider authorization |
| A CIA/NIST diagram is presented as implemented security or compliance | Framework language without scoped controls, tests and assessment is assurance theater | Tailor controls, assign owners, attach evidence, test effectiveness and state the unimplemented gaps |
| User, Developer and Critic reviews are performed by one unaccountable agent | Correlated output is mistaken for independent oversight | Separate human roles and evidence; use AI only as an advisory critic with no approval authority |
| No baseline, ablation or untouched holdout | Improvement cannot be attributed to the proposed architecture | Pre-register baseline, frozen test and one-change-at-a-time ablations |
| Acknowledged cases only are analyzed | Dropping unacknowledged cases biases triage-time results | Report coverage, missing outcomes and censoring sensitivity |
| Review burden uses frame count or observed days | Camera rate or missing days biases the denominator | Count unique episodes over independent eligible station-days |
| 8 GB/latency claims are estimates | Deployability claim is unproven | Benchmark the full signed path on the named Mac |
| Climate-resilience or health impact is inferred from faster alerts | Operational speed is not a causal outcome | Trace alert to changed action and confirmatory service/health evidence |
| Current unversioned directory is called reproducible | Reviews cannot bind code and evidence to a candidate | Attach an approved HydroShield Git remote and clean committed revision |

## Minimum next execution sequence

1. Resolve public dataset and checkpoint terms, provenance and pretraining/test
   overlap. The research-only versus commercial-compatible decision is open.
2. Freeze a public independent test and grouped split; if sequence groups cannot
   be established, select an independently sourced test. Train and reproduce a
   baseline and candidate and report pixel-space metrics and failure slices.
3. Continue the bounded satellite audit, including permitted GPM pixels and an
   independent event reference. Public results do not prove utility benefit.
4. After the public model and benchmark are ready, seek written utility
   authorization and a bounded native-format schema sample.
5. Build immutable inventory, dictionaries and independent expected-observation
   and eligible-station-day registries outside Git; audit and quarantine records.
6. Freeze target outcomes, workload budget, baseline, splits, metrics and stop
   rules with the operator and thesis supervisor. Generate the revision-bound
   equation receipt and duplicate/split audit.
7. Run the transparent target telemetry baseline and evaluate untouched groups.
   Target-camera evaluation requires a justified and authorized ablation.
8. Before deployment, verify calibration, ONNX parity, target-device performance,
   security and human release approval; then study operator outcomes under a
   defined authorized protocol. Silent shadow replay alone cannot demonstrate
   faster human acknowledgement.

## What the repository tests prove today

`uv run pytest -q` tests schemas, equation arithmetic, revision/digest tampering,
group leakage, advisory packet redaction, structured response validation,
service fail-closed paths and notebook syntax on synthetic fixtures. It does not
prove target data quality, model performance, provider safety, Mac performance,
operator usefulness or climate impact.

The local walkthrough notebooks are:

- `notebooks/hydroshield_data_engineering_math.ipynb` for equation receipts;
- `notebooks/hydroshield_pretraining_multi_agent.ipynb` for the deterministic
  review and disabled Gemini/ADK boundary; and
- `notebooks/hydroshield_water_quality_mvp.ipynb` for exploratory public-data
  EDA that remains outside the release evidence chain.

## Primary implementation links

- [`ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md`](ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md)
- [`../DIAGRAMS.md`](../DIAGRAMS.md)
- [`product_thesis_eq.md`](product_thesis_eq.md)
- [`DATA_ENGINEERING_NEXT_STEPS.md`](DATA_ENGINEERING_NEXT_STEPS.md)
- [`PRETRAINING_MULTI_AGENT_REVIEW.md`](PRETRAINING_MULTI_AGENT_REVIEW.md)
- [`research/MATH_EQUATION_SOURCES.md`](research/MATH_EQUATION_SOURCES.md)
- [`notebooks/README.md`](notebooks/README.md)
