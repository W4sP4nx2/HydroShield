# Critical gaps and riskiest assumptions

Proposed thresholds are experiment decisions, not measured performance.

## Top three assumptions for the narrow first use case

1. **Technical feasibility.** The public benchmark and deterministic turbidity-
   case replay can be reproduced without leakage, can expose missing or invalid
   evidence, and can run within the declared 8 GB Mac envelope. This is the
   first assumption to test because the project owner requires public readiness
   before target-utility outreach.
2. **Operator demand.** Fragmented sensor, SCADA, maintenance, laboratory and
   procedure evidence is a material source of delay for a duty operator during
   a heavy-rainfall/flood-related turbidity event. Existing alarms and procedures
   may already solve the problem; this needs authorized observation rather than
   inference from the technology.
3. **Outcome validity.** One traceable read-only case can reduce authenticated
   acknowledgement time without increasing false reviews, missed cases or
   unsafe confusion. This requires a frozen baseline and authorized shadow
   study; public data and fixture tests cannot answer it.

The weakest theory-of-change connection is **traceable case → faster qualified
acknowledgement with acceptable review burden**. A qualified treatment-site
operator can test the workflow, and an independent water-quality researcher can
adjudicate cases and review the comparison. Neither role or partnership is
currently confirmed.

The preceding connection is also critical: **authorized, semantically aligned
records → trustworthy traceable case**. The public benchmark and deterministic
replay test method reproducibility now; only a later bounded target-data audit
can test whether real source meanings and permissions align. The operational
tests, ally roles, pivot rule and learning log are in the
[riskiest assumption playbook](RISKIEST_ASSUMPTION_PLAYBOOK.md).

| Priority | Assumption or risk | Why thesis-critical | Smallest credible test | Decision rule | State |
| ---: | --- | --- | --- | --- | --- |
| 1 | A Santa Catarina public utility can supply traceable, permissioned, time-aligned source and outcome records. | Without provenance and outcomes, neither incidents nor response time can be evaluated. | Audit a bounded schema sample, controlled SHA-256 inventory and known cases. | Stop intake on unknown units/methods/scope, unresolvable clocks, absent authorization, or unauthorized compute location. | Missing |
| 2 | Anomaly onset and acknowledgement can be defined consistently. | The primary outcome can be biased by retrospective onset or automated delivery receipts. | Dual-adjudicate a sample and report agreement. | Pre-register definitions; count missing acknowledgements, never drop them. | Metric ready; protocol untested |
| 3 | Review burden is acceptable and eligible station-days are observable independently of received rows. | A safe workflow that pages constantly is unusable; a biased denominator hides failure. | Shadow replay with unique cases and a pre-registered eligible station-day table. | Exclude only documented planned outages; operator sets the budget before replay. | Endpoint ready; registry and budget missing |
| 4 | The selected raw-water turbidity rule identifies a review-worthy event at the first site and period. | Public row-level proxy scores cannot establish site transfer, event prevalence or operator relevance. | Frozen one-site event holdout plus seasonal and missingness slices. | No product claim from random row splits; report missed events and coverage. | Target data missing |
| 5 | Supplied sources can be joined without semantic drift. | Clock, unit, method, asset, or jurisdiction mismatch can manufacture an incident. | Replay aligned and deliberately conflicting cases. | Invalid supplied evidence blocks the case from RAG/formatting. | Contract code exists; production maps missing |
| 6 | Optional camera evidence transfers and adds value. | Camera work may consume the thesis while contributing little to water-quality triage. | Compare outcomes with and without vision; evaluate untouched cameras and hard negatives. | Keep camera optional; train only after target masks and an ablation justify it. | Unproven |
| 7 | Laboratory interpretation and policy revisions are complete enough for safe escalation. | Record presence or stale policy can manufacture an incident or unsafe advice. | Normal/abnormal/inconclusive lab tests plus stale/cross-scope policy negatives. | Trigger only on explicit approved abnormal interpretation; disable formatting without exact-scope policy. | Fixture logic exists; corpus missing |
| 8 | RAG can retrieve only approved, current, exact-scope evidence under adversarial conditions. | A poisoned, superseded, cross-utility or instruction-bearing document can turn fluent output into unsafe advice. | Build a versioned corpus/ground-truth set; test authenticated ingestion, scope/effective date, prompt injection, citations, actions, tombstones and clean rebuild. | Keep RAG disabled until every gate has a revision-bound pass; deterministic template remains the fallback. | Gate logic partial; corpus, lineage and evaluation missing |
| 9 | Pilot access, evidence and administration are protected and attributable. | Optional static bearer-token reads, no roles, no demonstrated transport/storage encryption and no durable audit are inadequate for utility evidence. | Identity/RBAC and revocation tests; transport/storage review; secret rotation; append-only audit and retention/deletion exercise. | Deny by default; no pilot with anonymous reads, shared credentials or untraceable administrative action. | Critical controls missing |
| 10 | The service can fail and recover without disrupting utility operations. | A single Mac, process and embedded index are a common failure domain. | Declare service window/SLO/RTO/RPO, then fault-inject Qdrant/Ollama/service failure and run backup/restore plus manual fallback. | Utility procedure remains available; measure recovery rather than asserting it. | Not measured |
| 11 | Local execution fits the 8 GB Mac at declared load. | Python, ONNX, Qdrant, and Ollama may exceed component estimates together. | Whole-path p50/p95/p99, errors, queue depth, peak RSS, swap, cold/warm runs at stated stations/corpus/concurrency. | Promote only against a named hardware/runtime and workload budget. | Not measured |
| 12 | A local LLM adds value beyond a deterministic template. | It adds memory, hallucination, prompt-injection and evaluation cost. | Compare template vs base model on untouched retrieval, schema, citation, action and refusal cases. | Use the simplest passing formatter; skip QLoRA unless a material vision- or language-specific experiment justifies it. | Deferred |
| 13 | Faster acknowledgement changes climate-resilience outcomes. | Speed alone may not preserve service or improve sampling. | Link case, acknowledgement, action, sampling, and outage records. | Report service hours only with a traceable changed action; otherwise no attribution. | Requires field pilot |
| 14 | A Gemini/ADK reviewer adds useful intelligence without leaking data or weakening authority. | Structured output can still be factually wrong; prompts and tools can expose utility evidence or create approval theater. | Replay a frozen aggregate-only advisory set against the deterministic gate and human reviewers. | Keep provider disabled unless it improves review work; no raw data, no tools, no approval action, environment-only key. | Safe adapter fixture-tested; live trial not authorized |

## Thesis gap to close immediately

The present gap is not notebook syntax or model size. Before target-utility
outreach, it is the absence of a completed reproducible public benchmark and a
deterministic, operator-facing turbidity-case replay. After that readiness gate,
the gaps are permissioned target records, a controlled inventory, frozen onset,
acknowledgement and eligible-station-day definitions, an approved procedure
corpus, deny-by-default identity, durable audit, recovery evidence and a whole-
path capacity result. Close those before enabling RAG or proposing a pilot.

## Experiment order

1. complete the reproducible public benchmark, terms and independent holdout;
2. build the deterministic read-only turbidity-case replay and acknowledgement audit;
3. independently review leakage, missingness, failure paths and the 8 GB envelope;
4. only then seek written authorization and a bounded one-site schema sample;
5. run the target data-quality, semantic-alignment and join audit;
6. freeze onset, acknowledgement, review, station-day and baseline definitions;
7. complete the NIST CSF owner review, identity/RBAC, durable audit and recovery evidence;
8. govern the exact-scope procedure corpus; keep RAG disabled until it passes;
9. run the authorized 90-day baseline and read-only shadow study;
10. link case, action and service evidence before any resilience-effect claim.

See [`THESIS_READINESS_WALKTHROUGH.md`](THESIS_READINESS_WALKTHROUGH.md) for the
full data-, model- and service-readiness checklist and accessible pipeline
diagrams. See the [riskiest assumption playbook](RISKIEST_ASSUMPTION_PLAYBOOK.md)
for the current test, the two marked theory-of-change connections and the
continue, narrow, pivot or stop log.
