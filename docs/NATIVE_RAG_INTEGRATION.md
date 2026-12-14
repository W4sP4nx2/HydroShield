# Native and RAG integration boundary

## Decision

Use Native later as an external, local MCP-governed context and audit ledger.
Keep Qdrant as the scoped vector index. Do not put raw frames, raw telemetry,
raw laboratory results, credentials, embeddings or control commands in Native.

The integration is pinned to the public Native snapshot at commit
`94352f9d90e62720e23c66269e2fe663f205e1c7`. That snapshot exposes a Rust
reference node backed by SQLite and a local MCP transport over standard I/O.
HydroShield does not claim that it provides a hosted HTTP service, generic
vector retrieval, a browser workbench, or a multi-user deployment.

## Runtime sequence

1. FastAPI validates an incoming case scope and the evidence contracts.
2. The case gate accepts frozen IoT/SCADA detector triggers or an approved
   abnormal laboratory interpretation; normal records remain context. Camera
   and climate are optional context.
3. Qdrant applies `jurisdiction` and `basin_id` filters before similarity search
   over the approved policy corpus.
4. The deterministic audit gate checks source quality, policy effectiveness,
   citations and allowed actions.
5. Ollama may format the already-approved evidence into a cited summary.
6. A human decides what operational or public-health process to invoke.
7. HydroShield may send Native a reference-only `create_record` operation with
   the case ID, scope, gate statuses, evidence record IDs, policy IDs and claim
   ceiling.

The projection is implemented by
[`build_native_case_operation`](../src/hydroshield/native_context.py). It uses a
deterministic idempotency key so retries do not create divergent audit receipts.

## Offline presentation and cache

`backend.app.rag.presentation.present_scoped_evidence` composes the existing
release policy and local Qdrant index with a caller-injected formatter. It
checks release eligibility, jurisdiction, basin, effective dates, policy
revision and chunk integrity before it supplies cited excerpts. The same
retrieval and citation checks run for cache hits. The local SQLite cache binds
the source receipt, matched chunk hashes, policy snapshot, scope, task, language,
index, model, provider and prompt revisions. It expires entries after 24 hours
and keeps at most 512 entries by default.

A formatter timeout, malformed response or unsupported citation leaves the
deterministic excerpts available. Synthetic tests exercise cache isolation,
expiry and failure handling with local Qdrant. Formatting has no backing
provider or service endpoint in this helper. Real summary or translation
fidelity requires a separately approved experiment.
[Provider and gate decision](ADR-013-ADVISORY-PROVIDERS-AND-TRAINING-GATES.md).

## Pilot-readiness boundary

The sequence above is an implemented fixture path, not a production security or
availability result. Before RAG can enter a shadow pilot, the project requires:

- deny-by-default named identities and roles for API and corpus administration;
- an approved policy corpus with source, approver, scope, effective/superseded
  dates, file hash, parser revision and a reproducible index-build digest;
- poisoning, prompt-injection, cross-scope, stale-policy, citation, unsupported-
  claim, approved-action, tombstone and clean-rebuild tests;
- durable audit export, per-utility isolation, encrypted evidence/index/backups,
  retention/deletion evidence and a tested secrets lifecycle; and
- deterministic-template and manual-procedure fallbacks plus monitoring,
  capacity, backup/restore, incident response and measured RTO/RPO.

The complete decision is [ADR-003](ADR-003-SECURITY-RESILIENCE-AND-RAG-READINESS.md).
Qdrant or Ollama availability must never become a dependency of plant operation.

## Isolation rules

| Component | Stores | Must not store or decide |
| --- | --- | --- |
| Source systems | Raw frames, historian records, sensor readings, lab records | RAG ranking or model release |
| Qdrant | Approved policy chunks, scoped metadata, optional reviewed incident vectors | Cross-basin results, human authority |
| Native | Policy metadata, lineage links, case gate receipts, human dispositions | Raw evidence, embeddings, medical or plant-control commands |
| Ollama | No durable source of truth; receives bounded cited context on demand | New thresholds, uncited actions, contaminant confirmation |
| Human authority | Reviews evidence and invokes approved procedures | Delegating high-risk authority to the formatter |

## License and deployment gate

Native is licensed AGPL-3.0-only. Before distributing a combined deployment or
offering it over a network, the product owner must obtain a written review of
source-availability and corresponding-source obligations. Until then the
integration remains optional, external, pinned, local, and replaceable.

Sources:

- [Native canonical repository](https://github.com/withnative/native)
- [HydroShield Native configuration](../configs/native_context.yaml)

