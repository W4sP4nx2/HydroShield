# ADR-003: security, service resilience, and RAG readiness

Status: accepted architecture decision, 2026-11-27  
Scope: local research architecture and any later shadow pilot

## Decision

HydroShield will use the NIST Cybersecurity Framework (CSF) 2.0 as a
non-prescriptive governance taxonomy and current/target profile. Confidentiality,
integrity, and availability (CIA) are the design lenses used to check individual
data flows. NIST SP 800-82 Rev. 3 supplies the additional safety and reliability
boundary for any future interaction with operational technology (OT) or SCADA.

This is a risk-management choice, not a claim that HydroShield is certified,
authorized, secure, or compliant with Brazilian law. Before a utility pilot, the
data owner and qualified Brazilian counsel must determine the applicable legal,
contractual, privacy, cybersecurity, and records-retention duties.

The security controls apply across the two-pipeline boundary accepted in
[`ADR-004`](ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md). Pipeline A protects the
development evidence and release bundle; Pipeline B validates that immutable
handoff and protects scoped operational and pilot evidence.

The two MVP outcome measures remain:

1. median minutes from anomaly onset to operator acknowledgement; and
2. false review cases per independently registered eligible station-day.

Security, recovery, capacity, retrieval quality, and 8 GB Mac feasibility are
release gates and engineering measures. They are not additional climate-impact
outcomes and cannot substitute for field evidence.

## Why this decision is needed now

The current implementation already fails closed on several evidence conditions,
hashes controlled artifacts, signs release bundles with HMAC-SHA256, pre-filters
retrieval by exact basin and jurisdiction, and has no plant-control path. Those
are useful integrity and safety properties. They do not constitute an adequate
security or availability case for a pilot.

In particular, the current API can run without a configured read token; the
token is static rather than identity- and role-bound; evidence and the embedded
vector index have no demonstrated encryption-at-rest or recovery procedure; the
audit trail is not a durable append-only security log; and the whole service is
a single-device failure domain. The policy corpus, retrieval ground truth, and
index-rebuild evidence required to validate RAG are also absent.

## Asset and trust boundary

Protected assets include raw and canonical utility evidence, laboratory and
operator records, camera frames, model/release artifacts, policy documents,
retrieval indexes, case receipts, audit records, credentials, and metric
denominators. Raw evidence remains outside Git. The default trust boundary is a
single utility-approved local environment. No cloud, hosted model, remote
telemetry, or cross-utility index is implicitly trusted or authorized.

The edge service is decision support only. It must remain operationally
independent from plant control: loss or compromise of HydroShield must not stop
the utility from monitoring or operating treatment equipment through its
approved procedures.

## CIA current/target profile

| Lens | Current evidence | Critical gap | Minimum pilot evidence |
| --- | --- | --- | --- |
| Confidentiality | Local-first design; data minimization; reference-only optional ledger; exact-scope filters; secrets supplied by environment | Optional read authentication; no named-user roles, transport-security proof, encryption-at-rest proof, secrets rotation, tested deletion/retention, or tenant-isolation evidence | Deny-by-default authenticated identity; least-privilege roles; TLS or documented equivalent local transport boundary; encrypted stores/backups; secret rotation and revocation test; retention/deletion receipt; cross-tenant negative test |
| Integrity | Source SHA-256 values; schema/scope/revision gates; signed release bundle; frozen policy/model revisions; human authority | Symmetric signing key has no demonstrated rotation/custody; no trusted-time evidence; no immutable audit log; no signed ingestion identity; no corpus/index attestation or revocation proof | Custodied key identifiers and rotation procedure; synchronized-clock check; append-only exported audit receipt; authenticated ingestion; corpus manifest and index-build digest; deletion/tombstone and clean rebuild test |
| Availability | Readiness endpoints; fail-closed analysis; deterministic path can remain independent of optional LLM; no control dependency | One Mac/process/index; no service objective, capacity envelope, monitoring, backup/restore drill, recovery targets, load shedding, or incident playbook | Named service window and SLO; p50/p95 latency and peak RSS under declared load; alerting; graceful deterministic-template fallback; backup/restore evidence; measured RTO/RPO; manual operating fallback and incident exercise |

## NIST CSF 2.0 current/target profile

The machine-readable profile is
[`configs/nist_csf_profile.yaml`](../configs/nist_csf_profile.yaml). A profile is
a structured statement of current and target outcomes, not an audit score.

| Function | Current position | Target before pilot |
| --- | --- | --- |
| GOVERN | Product claim ceiling, human authority, stop rules, and data-location boundary are documented | Name risk owner, system owner, data owner, incident roles, supplier requirements, exception process, and evidence review cadence |
| IDENTIFY | Source contracts, inventories, revisions, hashes, case scope, and model gates exist on fixtures | Complete the authorized target asset/data-flow inventory, threat model, dependency inventory, impact classification, and current/target profile approval |
| PROTECT | Local-first processing, minimum payloads, release integrity, and no command path | Enforce identity/RBAC, secure transport, encryption at rest, secrets lifecycle, hardened configuration, backups, and authenticated RAG ingestion |
| DETECT | Evidence validation, readiness checks, and negative-path receipts exist | Add security telemetry, authentication and corpus-change alerts, integrity monitoring, retrieval-drift tests, capacity monitoring, and tested escalation thresholds |
| RESPOND | Product fail-closed paths and pilot stop rules are documented | Approve and exercise an incident plan covering credential, evidence, corpus, model, index, privacy, and availability events |
| RECOVER | Components can be rebuilt manually from source in research | Prove clean rebuild and restore, measured RTO/RPO, key/corpus/model revocation, operator communications, and post-incident review |

NIST CSF Tiers may be used to discuss consistency of risk practices, but
HydroShield will not convert them into a maturity score or certification claim.

## RAG threat and evidence contract

RAG is disabled for pilot release until every gate below has objective evidence.
The local LLM is a formatter of approved evidence, not a policy authority.

| Risk | Required control | Verification evidence |
| --- | --- | --- |
| Stale, wrong-scope, or unofficial policy | Approved-source allow-list; jurisdiction/basin/station and effective-date validation before retrieval | Negative tests for cross-scope, expired, superseded, and undated documents |
| Corpus or index poisoning | Authenticated ingestion; reviewer approval; file hash, source URI, approver, effective dates, supersession link, parser revision, and index-build digest | Signed corpus manifest, rejected-ingestion receipts, and reproducible clean rebuild |
| Prompt injection in retrieved text | Treat corpus text as untrusted data; never expose tools or hidden instructions; allow only structured approved actions | Injection/adversarial corpus set with refusal and no-tool-call assertions |
| Citation laundering or unsupported synthesis | Claim-to-chunk support check; retrieved citation subset check; approved-action allow-list; schema validation | Frozen retrieval-and-generation test set with citation precision, unsupported-claim, and refusal results |
| Deleted or superseded content remaining searchable | Tombstone/revocation registry and rebuild from the approved manifest | Search-negative test after revocation and index digest change receipt |
| Retrieval outage or LLM failure | Deterministic approved template and direct source links; no lost case; explicit degraded state | Fault-injection test showing bounded latency and human-review routing |
| Cross-utility leakage | Physical or cryptographic tenant separation plus exact metadata filter before vector similarity | Cross-tenant negative test; per-tenant backup, restore, and deletion receipt |

Retrieval evaluation must report at least scope-filter accuracy, citation
precision, citation recall against an independently adjudicated set, unsupported
claim rate, approved-action violations, abstention/refusal behavior, and latency.
Model fluency is not a release metric.

## Availability, capacity, and feasibility contracts

The following equations are project-defined engineering contracts, not proof of
universal reliability:

\[
A_{service}=1-\frac{D_{unplanned}}{T_{scheduled}},
\]

where scheduled service time and unplanned decision-support downtime are fixed
before reporting. Planned maintenance and unknown periods are reported
separately rather than silently removed.

\[
RTO=t_{restored}-t_{declared},\qquad
RPO=t_{failure}-t_{latest\ verified\ restorable\ state}.
\]

Both are measured in a recovery exercise. A configuration value alone is not
evidence.

For a declared load scenario, the utilization diagnostic is

\[
\rho=\frac{\lambda}{c\mu}.
\]

Arrival rate \(\lambda\), worker count \(c\), and measured per-worker service
rate \(\mu\) must come from the same benchmark. The condition \(\rho<1\) is
necessary for steady-state capacity in the simplified queue model, not
sufficient evidence of acceptable latency or reliability. Report p50/p95/p99
latency, errors, queue depth, timeouts, peak RSS, swap, corpus size, station
count, and concurrent operators.

The promotion rule is deliberately conjunctive:

\[
G_{feasible}=G_{data}\,G_{security}\,G_{runtime}\,G_{operator}.
\]

Each term is Boolean and backed by a revision-bound receipt. A zero blocks the
release. Passing all four gates means only that the declared pilot evidence was
accepted; it does not prove that the system is secure, effective, or suitable
for another site.

## Technology decision by phase

| Layer | Current local research stack | Minimum pilot hardening | Later scale trigger; not current scope |
| --- | --- | --- | --- |
| Evidence and analytics | Python 3.12, pandas, NumPy, scikit-learn, PyTorch/Transformers in notebooks and modules | Frozen environment, SBOM/dependency scan, signed manifests, read-only canonical store and durable outcome/audit store | Orchestrated pipelines only after repeated scheduled workload justifies them |
| API | FastAPI, Pydantic, Uvicorn | Deny-by-default identity, RBAC, secure transport, rate/body limits, structured security logs, process supervision | Multiple instances and gateway only after measured concurrency/availability need |
| Deterministic inference | Frozen telemetry rules; optional ONNX Runtime vision | Signed artifacts, parity/holdout results, named-device latency and RSS | Hardware acceleration only after benchmark evidence |
| Retrieval | Embedded Qdrant with exact metadata pre-filter | Authenticated corpus pipeline, per-tenant isolation, backup/restore, index lineage, revocation and retrieval evaluation | Managed/external vector service only when corpus, tenancy, or availability measurements exceed the single-node envelope |
| Formatting | Deterministic template; optional loopback Ollama | Template remains authoritative fallback; model pinned, no tools, short lifetime, structured-output and injection tests | Larger model or hosted service only with written data authority and demonstrated gain |
| Operations | Local files, readiness endpoints, manual run | Durable append-only audit export, monitoring, alerting, recovery exercise, incident playbook | Central observability only under approved utility boundary |

## Satellite and foundation-model boundary

**Supersession note, 2026-11-27:** ADR-005 supersedes only the satellite-deferral
decision below. Public GPM/Sentinel context is now a core, non-triggering thesis
ablation. The security, RAG, edge, OT and human-authority decisions in this ADR
remain accepted.

Satellite data are a possible later source of flood, rainfall, drought, or
catchment context. They are not contamination labels and are not required for
the MVP. If a later research question justifies them, use STAC-compatible
catalogue queries, record acquisition/processing level, band/resolution/CRS,
cloud/quality masks, licence and item/asset identifiers, and keep spatial and
temporal groups on one split side.

Sentinel-2 has 13 instrument bands; the Level-2A surface-reflectance product
provides 12 reflectance bands because B10 is not included. Level-2A reduces the
atmospheric-correction burden but does not remove cloud masking, co-registration,
resampling, tiling, CRS, missingness, or provenance work. A three-channel
ImageNet-pretrained model is not directly compatible with an arbitrary
multispectral tensor without an explicit band-adaptation design, but it is
incorrect to call all ImageNet transfer useless. QLoRA was introduced for
quantized language-model fine-tuning and is not the default evidence-based
choice for a vision foundation model. Claims such as “preprocessing is 10x
harder,” “80% extra work,” or “deployment means tiling the Earth” are excluded
unless a bounded HydroShield experiment measures them.

The geospatial stack remains an offline research dependency: STAC-compatible
metadata plus rasterio/xarray and geopandas only when a bounded AOI requires
them. No satellite library or raw imagery is added to the edge API; compact,
provenance-linked summaries may enter a case after ADR-005 gates pass.

## Immediate order of work

1. Obtain written target-utility authority, a bounded schema sample, data-flow
   map, asset inventory, and named risk/data/system owners.
2. Freeze the outcome definitions and independently constructed eligible
   station-day registry; then run the deterministic replay.
3. Build an approved, versioned SOP corpus and retrieval ground truth before
   enabling RAG. Add authenticated ingestion, provenance, revocation, clean
   rebuild, injection, citation, action, and cross-tenant tests.
4. Replace optional/static API access with deny-by-default identity and roles;
   add secure transport, secrets lifecycle, durable audit, retention and
   deletion evidence.
5. Define the pilot service window, availability target, RTO/RPO, manual
   fallback, monitoring and incident plan; run backup/restore and failure
   exercises.
6. Benchmark the complete service on the named 8 GB Mac under a declared
   station/corpus/concurrency load. Keep the deterministic template if Ollama
   does not provide measured value within the resource budget.
7. Extend the pinned bounded public-satellite receipt with authorized GPM
   pixels and independent Sentinel quality/alignment review, then run the
   ADR-005 context-hidden/context-shown ablation. Only then consider
   target-camera training or satellite model training.

## Offline defensive telemetry benchmark

Use the two public BATADAL development CSVs for a replay of simulated
water-distribution telemetry. Publisher files and local copies must agree
by SHA-256. The replay measures review workload on assured-normal days and
coverage of contiguous, approximately labelled positive windows. The source
models one distribution network at one-hour cadence. HydroShield's intended
unit is a reviewed event and burden per eligible station-day at an authorized
site. The dataset gives no real plant or operator outcomes, target-site log
labels, or evidence about treatment, drinking-water safety or contamination.

Use development CSV 03 for 273 normal fit days, 46 threshold-calibration
days and 46 normal evaluation days in chronological order. Use the separate
partially labelled development CSV 04 for a diagnostic replay. Compare a
no-review reference against a normal-only median/MAD screen on pressure and
level observations. Exclude channels with zero fit-period MAD. Set the
threshold at the higher empirical 99.5th percentile of calibration scores.
Confirm after two consecutive above-threshold hours and count a new review
only on entry. Reset state at each period boundary. Credit a positive window
when a new review starts within its label bounds. Report time from its first
known-positive hour and keep misses in the coverage denominator. Count false
reviews only over the complete assured-normal evaluation days. The `-999`
rows stay unknown and receive separate workload counts. They supply neither
false positives nor confirmed negatives. Publish no pooled precision or F1.

After recording the first screen result, add one exploratory comparator that
measures cross-channel residuals. Fit PCA on the same normal, median/MAD-scaled
fit block, retaining the minimum number of components that explain at least
95% of fit variance. Use root-mean-square reconstruction residual as its score.
Calibrate and confirm with the same fixed percentile and two-hour rule. No
model selection uses CSV 04. The two screens share the diagnostic file, which
cannot serve as an independent final test for either method.

Keep this offline comparison out of the API, vision and RAG pipelines. Store
aggregate evidence and source hashes only. Require governed, independently
labelled site data and a separate evaluation to review any future shadow
use. [BATADAL data description](https://www.batadal.net/data.html) ·
[Taormina et al. 2018](https://doi.org/10.1061/%28ASCE%29WR.1943-5452.0000969)

## Evidence and source disposition

- [NIST CSF 2.0](https://doi.org/10.6028/NIST.CSWP.29) is the primary official
  governance taxonomy used for the six functions and current/target profiles.
- [NIST SP 800-82 Rev. 3](https://doi.org/10.6028/NIST.SP.800-82r3) is the
  primary official reference for the OT/SCADA safety, performance, and
  reliability boundary.
- [EPA water-sector cybersecurity assessments](https://www.epa.gov/cyberwater/cybersecurity-assessments)
  provide water-utility security context. They are US guidance, not Brazilian
  legal authority.
- Abdul et al., [“Confidentiality, Integrity and Availability in Network
  Systems: A Review of Related Literature”](https://doi.org/10.5281/zenodo.10464076),
  are used only as a secondary conceptual review of CIA, not as a control
  standard or assurance result.
- [Bitsight's framework overview](https://www.bitsight.com/blog/top-cybersecurity-frameworks-to-reduce-cyber-risk)
  is a practitioner taxonomy aid only; it cannot establish compliance,
  certification, or implementation.
- The Water Resilience Tracker's Brazil synthesis supplies climate-water and
  fragmented-governance context. It does not validate HydroShield, supply
  target data, or establish Brazilian operating or cybersecurity authority.
- [OGC STAC](https://www.ogc.org/standards/stac/) and the
  [Copernicus Sentinel-2 product description](https://dataspace.copernicus.eu/explore-data/data-collections/sentinel-data/sentinel-2)
  govern any later satellite metadata and product claims.

## Consequences

The project remains compact: no IAM platform, cluster, hosted vector service,
satellite pipeline, or extra foundation model is added during the present
research phase. The cost is that pilot readiness remains blocked until the
minimum evidence above exists. This is intentional. A polished local demo with
an ungoverned policy corpus, optional authentication, or no recovery proof must
not be described as deployable utility infrastructure.
