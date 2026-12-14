# HydroShield product requirements document

Status: canonical product contract, 2026-11-29  
The [current phase](PROJECT_PHASE_REVIEW.md) covers a synthetic review demo, local evidence replay and public research benchmarks. Field validation remains open.

## 1. Product decision

HydroShield is a local-first, read-only decision-support research product for
future Santa Catarina public-water use, with later replication across Brazil
only if evidence supports it. The first validation use case is one authorized
drinking-water treatment site, one heavy-rainfall or flood-related period and
one site-approved raw-water turbidity rule. That rule can open a **possible
water-quality incident**; GPM and Sentinel observations provide optional
climate context but cannot open the case or identify contamination. HydroShield
does not declare contamination, drinking-water compliance, causation or health
effects. Qualified operators, approved laboratories and public-health
authorities retain those decisions.

The primary climate benefit is adaptation: shortening the time between a
credible anomaly and operator acknowledgement without creating an unusable
false-review burden. Service hours are a secondary, attribution-dependent
outcome. HydroShield does not claim litres protected, illnesses avoided, or
uptime preserved without pilot records linking an alert to changed action.

### Climate relevance filter

The product does not attempt to represent every consequence of climate change.
The first MVP keeps only evidence that can affect the selected treatment-site
workflow.

| Climate topic | First-MVP decision | Claim boundary |
| --- | --- | --- |
| Changes in precipitation; heavier rainfall and inland flooding | **Direct context** for the selected intake and event window | Context can prioritize review but cannot identify a contaminant. |
| Raw-water turbidity during the selected event | **Primary operational signal** when a site-approved rule and sensor-quality checks pass | Turbidity is nonspecific and does not declare water unsafe. |
| Water-service and infrastructure disruption | **Future outcome context** | Claim only when a HydroShield case changed an action and a service record shows the effect. |
| Heatwaves, drought, wildfire, cyclones, storm surge and water scarcity | **Later-use-case context** | Not evaluated by the first MVP. |
| Glaciers, sea ice, sea level, ocean warming/acidification/deoxygenation, AMOC and permafrost | **Outside the first product scope** | No HydroShield indicator or causal claim. |
| Crop yields, fisheries, aquaculture, malnutrition and food security | **Outside the first product scope** | No dataset, intervention or beneficiary measure. |

## 2. User, problem, and job

**First customer hypothesis:** an operations or water-quality team at one Santa
Catarina drinking-water treatment site. The daily user is a qualified duty
operator or water-quality analyst; the buyer hypothesis is the operations,
water-quality or resilience manager. No customer, partnership or purchasing
decision has been validated.

**Problem hypothesis:** during heavy rainfall or flooding, an operator may need
to reconcile a raw-water turbidity signal, sensor health, SCADA history,
maintenance, process, laboratory and procedure records across separate systems.
Whether this creates material delay or cost remains an authorized-discovery
question, not a current finding.

**Job:** identify a credible change, assemble exact-scope evidence, find the
effective approved procedure, and route the case to the accountable person with
traceable uncertainty and less search time.

**Why it matters:** high raw-water turbidity can threaten treatment capacity
during heavy rainfall. Seqwater recorded a shutdown of the Mt Crosby East
Bank and West Bank plants on 31 January 2024 after elevated raw-water
turbidity. The Brisbane archive is a possible retrospective test of case
linkage. The pilot would use intake-level readings and the rule, event,
acknowledgement and adjudication records to test whether the evidence view
saves operator time. A larger matched cohort with routine days is needed to
estimate a repeatable effect. Households and businesses relying on the water
supply are indirect beneficiaries if a future study establishes a service
benefit. [Seqwater incident register, p. 31](https://www.seqwater.com.au/media/2703/download#page=31) ·
Matched comparison design (`outputs/Mt-Crosby-matched-workflow-benchmark.md`)

## 3. Case types and authority boundary

| Case type | Valid primary trigger | Optional context | Claim ceiling |
| --- | --- | --- | --- |
| `WATER_QUALITY_INCIDENT` | Frozen IoT/SCADA detector trigger or valid laboratory result with approved `ABNORMAL` interpretation and decision basis | Camera, normal laboratory results, and public satellite climate context | Possible incident requiring review; laboratory/human confirmation required |
| `FLOOD_CONTEXT` | Accepted camera observation or valid climate record explicitly marked `TRIGGERED` with a decision basis | IoT, SCADA, laboratory | Visible flood or environmental context, not contaminant identity |

The first validation study uses `WATER_QUALITY_INCIDENT` with one raw-water
turbidity rule. `FLOOD_CONTEXT`, camera evidence and broader multi-signal
operation remain implemented research capabilities outside that first outcome
study. Satellite context may accompany the turbidity case but is never its
primary trigger.

A camera is never a mandatory gate for a water-quality case. If camera evidence
is supplied, it must pass its own contract; degraded or ambiguous camera output
is preserved as context and routed for review where appropriate. Raw sources
are never concatenated into one multimodal training table.

## 4. Headline outcomes and technical gates

| Type | Measure | Required reporting |
| --- | --- | --- |
| Climate-resilience outcome | Median minutes from anomaly onset to operator acknowledgement | Baseline and shadow-pilot median, p90, acknowledged and unacknowledged counts, coverage, site/season strata |
| Operational burden | False review cases per eligible station-day | Unique adjudicated review episodes, pre-registered eligible station/UTC-days, total review rate, missed events, site/condition strata |
| Vision release gate | Waterline Boundary F1 within 3 pixels | Proposed threshold >= 0.82 on a frozen target-site holdout; undefined dry scenes reported separately |

The Boundary F1 threshold is proposed, not measured. A pilot must pre-register
its baseline period, station-day denominator, anomaly-onset rule, acknowledgement
event, case grouping, eligible station-day table, comparison period, and stop rules before evaluating the
headline outcomes.

## 5. Functional requirements

| ID | Requirement | Acceptance evidence |
| --- | --- | --- |
| FR-01 | Reject missing scope, explicit timezone, revision, or quality metadata. | Contract tests and rejection receipt |
| FR-02 | Preserve source-specific units, methods, calibration, detection limits, qualifiers, and hashes. | Canonical source tables and audit report |
| FR-03 | Create a water-quality case from at least one frozen IoT/SCADA detector trigger or approved abnormal laboratory interpretation without requiring a camera; record presence alone cannot trigger. | Case-envelope tests |
| FR-04 | Keep camera evidence optional; keep the core public satellite branch contextual and availability-aware; distinguish all context from a primary water-quality trigger. | `vision_context_status`, satellite-validity receipt and `trigger_source_kinds` |
| FR-05 | Join only record references within exact station, basin, jurisdiction, and declared time window. | Cross-scope and stale-record tests |
| FR-06 | Require an approved effective exact-scope policy before local RAG/formatting. | Scope, currency, citation, and action tests |
| FR-07 | Fail invalid supplied evidence, unsupported claims, missing citations, or unapproved actions to human review. | Negative-path tests and saved receipts |
| FR-08 | Calculate both headline pilot indicators with explicit numerators, denominators, missing acknowledgements, and coverage. | Pilot evaluation report |
| FR-09 | For the optional camera module, keep sites, sequences, incidents, and near duplicates on one split side. | Leakage audit |
| FR-10 | Promote camera inference only after target-site Boundary F1, ONNX parity, p95 latency, and peak RSS pass. | Revision-linked release dossier |
| FR-11 | Keep all plant, public-health, sampling, and public communications human-owned. | Operator disposition and audit record |
| FR-12 | Store only minimum, typed review and evidence-note records in the governed audit ledger; keep MCP as a local optional client of the API rather than a second authority. | Payload allow-list, role-separation, exact-digest, expiry, replay and hash-chain tests |
| FR-13 | Calculate pilot metrics through a non-persisting authenticated endpoint using an explicit eligible-station-day table. | `/metrics/pilot/evaluate` calculation tests; authentication is conditional and does not yet satisfy deny-by-default FR-17 |
| FR-14 | Require SHA-256, authorization status, label provenance, quality status, split rationale, and group ownership in training manifests. | Manifest audit tests |
| FR-15 | Bind every thesis metric to a named equation, source-table revision, grouping/slice, numerator and denominator where applicable, implementation function and test. | Mathematical data-contract tests and frozen metric receipt |
| FR-16 | Maintain an approved NIST CSF 2.0 current/target profile covering GOVERN, IDENTIFY, PROTECT, DETECT, RESPOND and RECOVER; treat it as risk evidence, not certification. | Revisioned profile, named owners, evidence review and profile contract tests |
| FR-17 | Deny governed writes and corpus administration by default; bind authenticated identities to least-privilege roles and record security-relevant actions. | Identity/RBAC, role-separation, expired/revoked credential, privilege and audit tests |
| FR-18 | Admit only approved, effective, exact-scope RAG documents through an authenticated pipeline with source hash, approver, dates, supersession, parser revision, index digest and clean-rebuild evidence. | Poisoning, injection, stale/cross-scope, tombstone, citation, action and rebuild tests |
| FR-19 | Preserve a deterministic evidence/template path and manual utility procedure during Qdrant, Ollama or service failure; prove backups, restoration, incident response and measured RTO/RPO. | Fault injection, fallback, backup/restore and incident exercise receipts |
| FR-20 | Publish a named deployment-profile capacity envelope for station count, corpus size, concurrency, latency, errors, queue depth, peak RSS and swap; isolate utilities before any multi-tenant scale. | Profile-specific whole-path load test and cross-tenant negative test |
| FR-22 | Keep direct typed Python as the canonical orchestration path; keep Ollama, LangChain/LangGraph and local stdio MCP optional and disabled by default. A digital write requires separate creator, approver and recorder identities plus an exact, expiring approval receipt. | Disabled-default tests, typed-contract tests, authorization and approval-replay tests |
| FR-21 | Preserve GPM, Sentinel-1 and Sentinel-2 source-item provenance, quality coverage, CRS/resolution, AOI/time grouping and development-frozen thresholds; compare the same cases with satellite context hidden and shown. | Satellite manifest, equation receipt, spatial-temporal leakage audit and operator-routing ablation |

## 6. Non-functional and safety requirements

- Local-first processing; no private utility data leaves an approved environment
  without written authorization.
- Apply CIA as a design lens and NIST CSF 2.0 as the current/target governance
  profile. This does not create a certification, compliance, authorization or
  proof-of-security claim.
- Read-only integrations during research and shadow testing; no SCADA command
  path.
- Deny access by default. A pilot requires named identities, least-privilege
  roles, secure transport, encrypted evidence/index/backups, managed secrets,
  tested retention/deletion, and durable security/audit exports. The present
  optional static bearer-token configuration does not satisfy this requirement.
- Hard authorization, schema, scope, time, policy and claim gates precede
  probabilistic scoring, vector retrieval and any local LLM call. Numeric
  thresholds must identify their regulatory, utility, manufacturer, training or
  pilot basis; unvalidated placeholders cannot authorize release.
- Use the named profiles in ADR-011. An 8 GB Mac is one local-research benchmark,
  not a product requirement. Training and runtime evidence never transfer
  between profiles without a new measured acceptance record.
- A healthy process is not an available service. Define the scheduled service
  window, availability objective, capacity envelope, recovery-time objective,
  recovery-point objective, monitoring, incident roles and manual fallback;
  verify them through load, failure and restore exercises.
- Treat retrieved text as untrusted data. The local LLM has no tools or decision
  authority and may only format verified citations and approved actions. RAG
  remains disabled for pilot release until corpus provenance, revocation,
  retrieval quality, prompt-injection, outage and cross-tenant tests pass.
- The first vision baseline is supervised SegFormer-B0 transfer learning from
  reviewed masks. It is not distillation. A teacher-student experiment requires
  a separately authorized teacher, teacher-output lineage and a passed
  supervised baseline.
- Every released result names the site, period, data/model/policy revisions,
  exclusions, missingness, and denominators.
- Stop the pilot when evidence is untraceable, review burden exceeds the written
  budget, operators report unsafe confusion, or cross-scope evidence appears.

## 7. Data required before a defensible pilot

The current public tables are sufficient for exploratory code paths only. They
do not replace permissioned utility outcomes or laboratory provenance. The
first release study requires records for one site and one turbidity station:
timestamps, units, method, calibration/quality flags, threshold and persistence
rule, sensor maintenance, relevant SCADA/process history, available laboratory
provenance, operator acknowledgements and dispositions, event grouping,
eligible station-days, policy revisions and seasonal coverage. Camera training
is optional and outside the first outcome study.

Public satellite data form a core climate-context branch and can be engineered
before utility access. They still require a named source-water AOI, UTC window,
provider/collection/item/asset identifiers, processing revision, terms, CRS,
resolution, quality masks, hashes and spatial-temporal groups. GPM rainfall and
Sentinel surface-water summaries cannot supply contamination labels, operator
acknowledgements, laboratory provenance or field-effect evidence. The accepted
contract is [ADR-005](ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md).

The exact request and schemas are in
[`DATA_REQUEST_AND_PILOT_PROTOCOL.md`](DATA_REQUEST_AND_PILOT_PROTOCOL.md).

## 8. Evidence gates and current phase

| Gate | Proof required | Current state |
| --- | --- | --- |
| Product contract | Claim, user, case type, outcomes, stop rules | Implemented in docs/config/code |
| Data rights and provenance | Written authorization, immutable revisions, data dictionary | Missing for a target utility |
| Replay readiness | Valid multi-source timestamps, groups, units, quality and dispositions | Missing |
| Satellite-context readiness | Pinned real scenes, AOI/time/processing provenance, quality/alignment audit, calibrated thresholds and hidden-versus-shown ablation | Bounded real Sentinel receipt exists; GPM pixels, independent quality review, calibrated thresholds and ablation missing |
| Vision data readiness | Reviewed target-camera masks and frozen grouped split | Missing |
| Model readiness | Held-out result, calibration, ONNX parity | Missing |
| Edge readiness | Whole-path latency and RSS on the named Mac | Missing |
| Pilot readiness | Baseline, workload budget, SOP corpus, operator protocol | Missing |
| Security readiness | Approved NIST CSF current/target profile, deny-by-default identity/RBAC, secure transport/storage, secrets lifecycle and durable audit | Profile implemented; pilot controls and evidence missing |
| RAG readiness | Approved versioned corpus, authenticated ingestion, index lineage/revocation, retrieval ground truth, injection/citation/action and outage tests | Gate code exists on fixtures; corpus and release evidence missing |
| Availability and recovery | Service objective, capacity envelope, monitoring, deterministic/manual fallback, backup/restore, incident exercise and measured RTO/RPO | Missing |
| Scale boundary | Declared station/corpus/concurrency envelope and cross-utility isolation | Missing; single-device research architecture only |
| Field effectiveness | Faster acknowledgement without unacceptable review burden | Not measured |

The immediate milestone is a reproducible public-data benchmark and
deterministic turbidity-case replay with frozen contracts, missingness and
leakage checks, a read-only operator timeline, acknowledgement audit and metric
calculation. External target-data work starts only after that public-readiness
gate, as directed by the project owner. Written authority, a controlled target
manifest and a bounded schema sample then precede any baseline or shadow study.
TPU, reinforcement learning, multi-agent systems and agentic RAG are outside
the active MVP.

ClimateBench v2 is a methodological reference, not the HydroShield product
benchmark. Its admissibility, holdout, leakage, out-of-distribution and
multi-metric design principles inform the evaluation plan, but its climate-
projection targets, variables, ensembles, scores and thresholds do not measure
the utility workflow. The decision and minimal lifecycle are frozen in
[`ADR-002`](ADR-002-MINIMAL-DATA-ENGINEERING-AND-CLIMATEBENCH.md).

Security, availability, RAG and scale decisions are frozen in
[`ADR-003`](ADR-003-SECURITY-RESILIENCE-AND-RAG-READINESS.md). They are
engineering release gates; they do not add a third headline product outcome.
Public satellite climate context is now a core MVP ablation under
[`ADR-005`](ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md). Its equations are
fixture-tested, and one bounded controlled run processes real Sentinel-1/2
pixels while pinning GPM metadata. GPM accumulation, calibrated thresholds,
event ground truth and a satellite-effect result do not exist. Satellite data
remain context, never contamination evidence or a new headline outcome.

HydroShield is therefore an **implemented and fixture-tested local research
architecture**, not a target-site validated contamination detector or production
utility system. Implementation evidence, exploratory proxy measurements,
target-site validation and field-effect evidence remain separate claim levels in
the [thesis evidence ledger](research/EVIDENCE_CLAIM_LEDGER.md).

## 9. Research basis

- [EPA Water Quality Surveillance and Response](https://www.epa.gov/waterresilience/water-quality-surveillance-and-response)
  frames utility surveillance as a system of components and response procedures.
- [EPA Online Water Quality Monitoring resources](https://www.epa.gov/waterresilience/online-water-quality-monitoring-resources)
  support online monitoring as an early-detection capability rather than a
  substitute for confirmatory analysis.
- [EPA drinking-water analytical methods](https://www.epa.gov/dwanalyticalmethods/learn-about-drinking-water-analytical-methods)
  establish the role of approved methods in regulatory analysis.
- [EPA National Primary Drinking Water Regulations](https://www.epa.gov/ground-water-and-drinking-water/national-primary-drinking-water-regulations)
  define contaminant-specific standards and treatment techniques.
- [NASA GPM applications](https://gpm.nasa.gov/resources/faq/how-gpm-data-used-real-world-applications)
  describe precipitation data uses including flood and drought applications.
- [NIST Cybersecurity Framework 2.0](https://doi.org/10.6028/NIST.CSWP.29)
  supplies the non-prescriptive GOVERN, IDENTIFY, PROTECT, DETECT, RESPOND and
  RECOVER taxonomy and current/target profile method.
- [NIST SP 800-82 Rev. 3](https://doi.org/10.6028/NIST.SP.800-82r3) frames the
  distinct safety, reliability and performance requirements of operational
  technology. HydroShield remains outside the SCADA command path.
- [EPA water-sector cybersecurity assessments](https://www.epa.gov/cyberwater/cybersecurity-assessments)
  provide water-utility security context but are not Brazilian legal authority.

## 10. Thesis research question

For one future authorized drinking-water treatment site in shadow mode, does a
local, source-contract-validated case for one heavy-rainfall/flood-related raw-
water turbidity event reduce onset-to-authenticated-acknowledgement time versus
a pre-registered 90-day baseline while keeping false reviews within the
operator's written station-day budget and preserving complete traceability?

The nested satellite question is whether showing provenance-linked rainfall and
surface-water context improves evidence completeness or operator routing versus
the same cases with that context hidden. It is secondary to the two product
outcomes and must not be answered with water-index accuracy alone.

## 11. Readiness implementation

The operational walkthrough and machine-enforced data, model and service gates
are defined in
[`DATA_MODEL_SERVICE_READINESS.md`](DATA_MODEL_SERVICE_READINESS.md). The
equations that connect cleaning, EDA, detector selection, calibration, release
and pilot outcomes are authoritative in
[`product_thesis_eq.md`](product_thesis_eq.md).
